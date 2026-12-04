"""AI 審查員的規則版與 LLM 輸出驗證（F-64，README 13.7）：純程式，不經模型。

rule_questions(view, policy)：mock 或模型輸出格式不合時用，題目由固定規則從疑點與比率產生，數字從 view 帶入。
parse_llm_questions(text)：驗證模型回的 JSON；不合格丟 CreditError（呼叫端改用 rule_questions）。

view（報告的唯讀快照，report.reviewer_view()；主對話照這個組）：
  {
    "case":        get_credit_case 的案件（套過 override），
    "borrower":    get_borrower_profile（遮罩過），
    "financials":  analyze_financials，
    "relationship": analyze_bank_relationship，
    "crossval":    cross_validate，
    "need":        estimate_credit_need，
    "collateral":  evaluate_collateral，
    "score":       score_credit，
    "terms":       propose_terms（amount＝目前建議額度），
    "external":    get_external_checks,
  }
  缺的鍵當作空 dict；不會修改 view。

規則（依序，最後依嚴重度排序、截在 policy.review_questions.max）：
1. 每個 high 疑點一題 high（第 6 段）
2. 每個 medium 疑點一題 medium（第 6 段）
3. DSO 比前一年增加 > 30 天、而且 X-04 沒有觸發 → 一題 medium（第 4 段）
4. 建議額度／週轉金建議上限 > wc_warn_ratio，或營授比 > max_loan_to_revenue → 一題 medium（第 7 段）
5. 聯徵有逾期或退票（R-C10 WARN）→ 一題 low（第 2 段）
不到 min 題時，依序補：還款來源（第 8 段）、擔保與保障（第 9 段）、產業展望（第 3 段），嚴重度 low。
CR-001（建議額度 350 萬）：X-01 high、X-02 high、X-04 medium、聯徵 low → 4 題、2 題 high。
"""
from __future__ import annotations

import json
import re

from .store import CreditError

SEVERITIES = ("high", "medium", "low")
_ORDER = {s: i for i, s in enumerate(SEVERITIES)}


def _pct(x) -> str:
    return "—" if x is None else f"{abs(x) * 100:.0f}%"


def _money(x) -> str:
    return "—" if x is None else f"{int(x):,} 元"


def _finding_question(f: dict) -> tuple[str, list[dict]]:
    fid = f["finding_id"]
    a, b = f["a"], f["b"]
    ev = [{"label": a["label"], "value": a["value"]}, {"label": b["label"], "value": b["value"]}]
    if f.get("diff_pct") is not None:
        ev.append({"label": "差異比例", "value": f["diff_pct"]})
    if fid == "X-01":
        q = (f"{a['label']} {_money(a['value'])} 比 {b['label']} {_money(b['value'])} 多約 {_pct(f['diff_pct'])}，"
             "差額從哪裡來？是否有未申報的銷售、認列時點不同或關係人交易？")
    elif fid == "X-02":
        q = (f"財報營收成長 {_pct(a['value'])}，但本行入帳{'減少' if (b['value'] or 0) < 0 else '只增加'} "
             f"{_pct(b['value'])}，差距 {_pct(f['diff'])}；主要收款帳戶在哪裡？是否有他行帳戶？")
    elif fid == "X-03":
        q = f"本行入帳只占 401 銷項的 {_pct(f['diff_pct'])}，其餘貨款從哪個帳戶收？"
    elif fid == "X-04":
        d = f.get("detail") or {}
        q = (f"應收帳款成長 {_pct(a['value'])}，遠高於營收成長 {_pct(b['value'])}，DSO 從 {d.get('dso_prev')} 天拉長到 "
             f"{d.get('dso_latest')} 天；是否有大客戶延遲付款或放寬收款條件？有沒有呆帳風險？")
        ev.append({"label": "DSO 增加（天）", "value": d.get("dso_change")})
    elif fid == "X-05":
        q = f"毛利率從 {_pct(a['value'])} 變成 {_pct(b['value'])}，原因是什麼？是否持續？"
    elif fid == "X-06":
        q = f"存貨天數從 {a['value']} 天增加到 {b['value']} 天，是否有滯銷或囤貨？"
    else:
        q = f"最近 3 個月日均餘額 {_money(b['value'])} 比前 9 個月平均 {_money(a['value'])} 下降，資金流向哪裡？"
    return q, ev


def rule_questions(view: dict, policy: dict) -> list[dict]:
    g = lambda k: view.get(k) or {}  # noqa: E731
    cv, need, terms, fin, ext, coll = g("crossval"), g("need"), g("terms"), g("financials"), g("external"), g("collateral")
    qs: list[dict] = []
    findings = cv.get("findings") or []
    for sev in ("high", "medium"):
        for f in findings:
            if f.get("severity") == sev:
                q, ev = _finding_question(f)
                qs.append({"severity": sev, "section_id": "c6_findings", "question": q, "evidence": ev,
                           "finding_id": f["finding_id"]})
    years = fin.get("years") or []
    x04 = any(f.get("finding_id") == "X-04" for f in findings)
    if len(years) >= 2 and not x04 and years[-1].get("dso") is not None and years[-2].get("dso") is not None:
        change = round(years[-1]["dso"] - years[-2]["dso"], 1)
        if change > (policy.get("crossval") or {}).get("x04_dso_days", 30):
            qs.append({"severity": "medium", "section_id": "c4_financials",
                       "question": f"DSO 從 {years[-2]['dso']} 天拉長到 {years[-1]['dso']} 天，收款狀況是否惡化？",
                       "evidence": [{"label": f"{years[-2]['year']} 年 DSO", "value": years[-2]["dso"]},
                                    {"label": f"{years[-1]['year']} 年 DSO", "value": years[-1]["dso"]}]})
    amount = terms.get("amount") or need.get("requested")
    cap = need.get("wc_cap")
    ratio = round(amount / cap, 4) if amount and cap else None
    rev = need.get("latest_revenue")
    ltr = None
    if amount is not None and rev:
        ltr = round((int(need.get("bank_loans_total") or 0) + int(need.get("other_loans_total") or 0) + int(amount)) / rev, 4)
    wc_high = (g("case").get("facility_type", need.get("facility_type")) == "working_capital"
               and (ratio is None or ratio > float(policy.get("wc_warn_ratio", 1.2))))
    if wc_high or (ltr is not None and ltr > float(policy.get("max_loan_to_revenue", 0.4))):
        qs.append({"severity": "medium", "section_id": "c7_need",
                   "question": f"建議額度 {_money(amount)} 是週轉金建議上限 {_money(cap)} 的 "
                               f"{'—' if ratio is None else f'{ratio * 100:.0f}%'}、營授比 "
                               f"{'—' if ltr is None else f'{ltr * 100:.1f}%'}；額度的依據是什麼？",
                   "evidence": [{"label": "建議額度", "value": amount}, {"label": "週轉金建議上限", "value": cap},
                                {"label": "建議額度／上限", "value": ratio}, {"label": "營授比", "value": ltr}]})
    jcic = ext.get("jcic") or {}
    rp = jcic.get("responsible_person") or {}
    if jcic.get("overdue_12m") or jcic.get("bounced_checks_12m") or rp.get("overdue_12m") or rp.get("bounced_checks_12m"):
        qs.append({"severity": "low", "section_id": "c2_borrower",
                   "question": f"聯徵顯示負責人近 12 個月逾期 {rp.get('overdue_12m', 0)} 次、企業逾期 "
                               f"{jcic.get('overdue_12m', 0)} 次；原因是什麼？是否已結清、會不會再發生？",
                   "evidence": [{"label": "負責人近 12 個月逾期次數", "value": rp.get("overdue_12m", 0)},
                                {"label": "企業近 12 個月逾期次數", "value": jcic.get("overdue_12m", 0)}]})
    limits = policy.get("review_questions") or {}
    qmin, qmax = int(limits.get("min", 3)), int(limits.get("max", 8))
    fillers = [
        {"severity": "low", "section_id": "c8_repayment",
         "question": "主要還款來源是營業現金流嗎？如果營收下滑 20%，還款能力會如何？",
         "evidence": [{"label": "最近一年營收", "value": rev},
                      {"label": "最近一年淨利率", "value": years[-1].get("net_margin") if years else None}]},
        {"severity": "low", "section_id": "c9_collateral",
         "question": "本案的擔保與保證涵蓋率是否足夠？有沒有其他可以補強的擔保？",
         "evidence": [{"label": "涵蓋率", "value": coll.get("coverage_ratio")},
                      {"label": "擔保放款值", "value": coll.get("collateral_loan_value")}]},
        {"severity": "low", "section_id": "c3_business",
         "question": "產業景氣與主要客戶集中度如何？前三大客戶占營收多少？",
         "evidence": [{"label": "產業", "value": g("borrower").get("industry_label")}]},
    ]
    for f in fillers:
        if len(qs) >= qmin:
            break
        qs.append(f)
    qs.sort(key=lambda q: _ORDER[q["severity"]])
    qs = qs[:qmax]
    return [{"question_id": f"Q{i}", **q} for i, q in enumerate(qs, 1)]


def _extract_json(text: str):
    text = (text or "").strip()
    m = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    if m:
        text = m.group(1).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    for open_c, close_c in (("[", "]"), ("{", "}")):
        s, e = text.find(open_c), text.rfind(close_c)
        if s != -1 and e > s:
            try:
                return json.loads(text[s:e + 1])
            except json.JSONDecodeError:
                continue
    raise CreditError("審查員輸出不是合法的 JSON")


def parse_llm_questions(text: str, policy: dict | None = None) -> list[dict]:
    """驗證模型輸出：接受 [...] 或 {"questions": [...]}；每題要有 question（非空字串）、severity（high／medium／low）；
    section_id 預設 c6_findings、evidence 預設 []。至少 1 題，超過 max 題只取前面的。不合格丟 CreditError。"""
    data = _extract_json(text)
    if isinstance(data, dict):
        data = data.get("questions")
    if not isinstance(data, list) or not data:
        raise CreditError("審查員輸出沒有題目清單")
    qmax = int(((policy or {}).get("review_questions") or {}).get("max", 8))
    out = []
    for i, q in enumerate(data, 1):
        if not isinstance(q, dict):
            raise CreditError(f"第 {i} 題不是物件")
        question = q.get("question")
        if not isinstance(question, str) or not question.strip():
            raise CreditError(f"第 {i} 題缺少 question")
        sev = str(q.get("severity") or "").lower()
        if sev not in SEVERITIES:
            raise CreditError(f"第 {i} 題的嚴重度 {q.get('severity')!r} 不合法（只能 high／medium／low）")
        ev = q.get("evidence") or []
        if not isinstance(ev, list):
            raise CreditError(f"第 {i} 題的 evidence 不是陣列")
        ev = [e if isinstance(e, dict) else {"label": str(e), "value": None} for e in ev]
        out.append({"question_id": f"Q{len(out) + 1}", "severity": sev,
                    "section_id": str(q.get("section_id") or "c6_findings"), "question": question.strip(),
                    "evidence": ev})
    return out[:qmax]
