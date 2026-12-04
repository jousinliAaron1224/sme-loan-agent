"""授信合規檢查（F-62，R-C01～R-C15，README 13.5.1）：純程式判斷，不經模型（T-HN-056）。

這個檔案**不 import LLM 閘道或任何模型 SDK**；數字追溯直接用流程 B 的 wealth.numbers（純函式）。
輸出格式跟流程 B 的 check_compliance 相同（前端 CompliancePanel 共用）：
  {rule_version, checked_at, case_id, customer_id, as_of, results: [{rule_id, title, severity, status, message,
   evidence, basis}], block_count, warn_count, blocks, warns}
整份輸出會經過 masking.mask_obj（證據裡不會出現沒遮罩的身分證字號、統編）。

ci（check input）欄位（計畫第 4 節）：
  case（套過 override）、borrower、documents、external、crossval、need、collateral、score、terms、related、
  sections: {section_id: {text, addresses} 或 str}、cover_text、recorded_findings（第 6 段表格存的疑點）、
  review_questions: [{question_id, severity, answered}]、facts: [float]、checked_at。
  case 以外的工具結果缺了會用 build_results() 從 store 重算（case_override 從 ci.case 推回）。
  「最終額度」＝terms.amount（沒有 terms 時用 case.requested_amount）。

判斷補充：
- R-C03：用 store 重算 cross_validate（不信任 ci.crossval），每個 high／medium 疑點都要在 c6_findings 的
  addresses 裡，而且 recorded_findings 有同代號、同嚴重度、a／b 數值相同（4 位小數）的一筆。
- R-C04：利害關係人＋（無擔保 或 擔保放款值 < 最終額度）→ BLOCK。R-C05：利害關係人＋擔保 → 一律 WARN
  （利率不低於同評等區間下限；額度 ≥ interested_party_board_threshold 時另標「需董事會決議」）。
- R-C08 只看 facility_type＝working_capital；最終額度／wc_cap > wc_block_ratio → BLOCK、> wc_warn_ratio → WARN；
  wc_cap＝0 → BLOCK。R-C10：拒絕往來 → BLOCK；企業或負責人近 12 個月有逾期或退票 → WARN。
- R-C11：terms.approval_level 要等於 approval_level(最終額度, case.secured, score.rating)，段落文字提到的
  其他核決層級名稱也算錯。R-C12：沒有審查題目時不觸發；有 high 沒回覆 → BLOCK。
- R-C14：禁用語前面緊接否定詞（「不代表已核准」）不算；cover_text 要含 policy.ai_disclaimer；
  cover 與段落不得有 UNMASKED_RE 命中。
"""
from __future__ import annotations

import re
from datetime import datetime
from typing import Any, Callable

from ..wealth.numbers import collect_facts, untraced_numbers
from .approval import approval_level, level_names
from .collateral import evaluate_collateral
from .crossval import cross_validate
from .documents import check_documents, total_credit_for
from .external import get_external_checks
from .financials import analyze_financials
from .limits import related_limits
from .masking import UNMASKED_RE, mask_obj
from .need import estimate_credit_need
from .relationship import analyze_bank_relationship
from .scoring import score_credit
from .store import CreditStore
from .terms import propose_terms

BLOCK, WARN = "BLOCK", "WARN"
NEGATION_PREFIXES = ("不代表", "不構成", "不等於", "不得", "不能", "並非", "不是", "沒有", "尚未", "未", "非", "不", "無")
OVERRIDE_KEYS = ("requested_amount", "secured", "collateral_ids", "guarantors", "sme_guarantee_requested",
                 "documents_received", "purpose_code", "purpose_text", "facility_type", "tenor_months", "repayment")
RESULT_KEYS = ("case", "borrower", "documents", "external", "financials", "relationship", "crossval", "need",
               "collateral", "score", "terms", "related")


# ---------------------------------------------------------------- 組工具結果（測試、mock 與缺欄位時用）
def build_results(store: CreditStore, case_id: str, case_override: dict | None = None, amount: int | None = None,
                  conditions: list[str] | None = None) -> dict:
    """依序跑完所有引擎函式，回 {case, borrower, documents, external, financials, relationship, crossval, need,
    collateral, score, terms, related}（已遮罩、可 json.dumps）。amount 是最終建議額度（沒給＝申請額度）。"""
    case = store.merged_case(case_id, case_override)
    final = int(amount if amount is not None else case["requested_amount"])
    out: dict[str, Any] = {"case": case, "borrower": store.borrower(case["customer_id"])}
    out["documents"] = check_documents(store, case_id, case_override)
    out["external"] = get_external_checks(store, case_id)
    out["financials"] = analyze_financials(store, case_id)
    out["relationship"] = analyze_bank_relationship(store, case_id)
    out["crossval"] = cross_validate(store, case_id)
    out["need"] = estimate_credit_need(store, case_id, case_override)
    out["collateral"] = evaluate_collateral(store, case_id, case_override)
    out["score"] = score_credit(store, case_id, {**out, "amount": final})
    out["terms"] = propose_terms(store, case_id, final, out["need"], out["score"], case_override, conditions)
    out["related"] = related_limits(store, case_id, final, bool(case.get("secured")))
    return mask_obj(out)


# ---------------------------------------------------------------- 檢查情境
class Ctx:
    def __init__(self, ci: dict, store: CreditStore):
        self.ci = ci
        self.store = store
        self.policy = store.policy
        case = ci.get("case") or {}
        case_id = case.get("case_id") or ci.get("case_id")
        if not case_id:
            raise ValueError("ci 缺少 case 或 case_id")
        base = store.case(case_id)
        override = {k: case[k] for k in OVERRIDE_KEYS if k in case and case[k] != base.get(k)}
        self.case_id = case_id
        self.case = store.merged_case(case_id, override)
        missing = [k for k in RESULT_KEYS if k != "case" and not ci.get(k)]
        terms_amount = (ci.get("terms") or {}).get("amount")
        built = build_results(store, case_id, override, terms_amount) if missing else {}
        self.r = {k: (ci.get(k) or built.get(k)) for k in RESULT_KEYS}
        self.r["case"] = self.case
        self.borrower = self.r["borrower"] or {}
        self.terms = self.r["terms"] or {}
        self.amount = int(self.terms.get("amount") or self.case.get("requested_amount") or 0)
        self.secured = bool(self.case.get("secured"))
        self.sections: dict[str, str] = {}
        self.addresses: dict[str, list[str]] = {}
        for sid, v in (ci.get("sections") or {}).items():
            if isinstance(v, dict):
                self.sections[sid] = str(v.get("text") or "")
                self.addresses[sid] = list(v.get("addresses") or [])
            else:
                self.sections[sid] = str(v or "")
                self.addresses[sid] = []
        self.cover = str(ci.get("cover_text") or "")


def _r(fail: bool, message_fail: str, message_pass: str, evidence: dict | None = None,
       severity: str | None = None) -> tuple[bool, str, dict, str | None]:
    return fail, (message_fail if fail else message_pass), (evidence or {}), severity


def _negated(text: str, index: int) -> bool:
    return any(text[max(0, index - len(p)):index] == p for p in NEGATION_PREFIXES)


def banned_hits(text: str, policy: dict) -> list[dict]:
    """單段文字的禁用語（否定語境不算）。回 [{phrase, index, context}]。"""
    hits = []
    for phrase in policy.get("banned_phrases") or []:
        for m in re.finditer(re.escape(phrase), text or ""):
            if not _negated(text, m.start()):
                hits.append({"phrase": phrase, "index": m.start(),
                             "context": text[max(0, m.start() - 12):m.end() + 12]})
    return hits


def _same(x, y) -> bool:
    if x is None or y is None:
        return x is None and y is None
    try:
        return round(float(x), 4) == round(float(y), 4)
    except (TypeError, ValueError):
        return x == y


def _val(side) -> Any:
    return side.get("value") if isinstance(side, dict) else side


# ---------------------------------------------------------------- 規則（每條一個函式）
def rule_c01(ctx: Ctx):
    docs = ctx.r["documents"] or {}
    missing = docs.get("missing") or []
    return _r(bool(missing), f"應備文件不齊：缺 {'、'.join(m['code'] + ' ' + m['name'] for m in missing)}；流程應停止，請先補件",
              "應備文件齊全", {"missing": missing, "received": docs.get("received")})


def rule_c02(ctx: Ctx):
    threshold = int(ctx.policy.get("audited_fs_threshold", 30_000_000))
    total = total_credit_for(ctx.store, {**ctx.case, "requested_amount": ctx.amount})
    received = ctx.case.get("documents_received") or []
    fail = total >= threshold and "D08" not in received
    return _r(fail, f"總授信（含本案）{total:,} 元達 {threshold:,} 元，缺會計師查核報告（D08）",
              "總授信未達門檻或已附會計師查核報告",
              {"total_credit": total, "threshold": threshold, "has_D08": "D08" in received})


def rule_c03(ctx: Ctx):
    fresh = cross_validate(ctx.store, ctx.case_id)
    required = [f for f in fresh["findings"] if f["severity"] in ("high", "medium")]
    addressed = set(ctx.addresses.get("c6_findings") or [])
    recorded = {str(f.get("finding_id")): f for f in (ctx.ci.get("recorded_findings") or [])}
    problems = []
    for f in required:
        fid = f["finding_id"]
        if fid not in addressed:
            problems.append({"finding_id": fid, "problem": "第 6 段沒有說明（addresses 沒有這個代號）"})
        rec = recorded.get(fid)
        if rec is None:
            problems.append({"finding_id": fid, "problem": "第 6 段疑點表沒有這個疑點"})
            continue
        if rec.get("severity") != f["severity"]:
            problems.append({"finding_id": fid, "problem": f"嚴重度被改成 {rec.get('severity')}（應為 {f['severity']}）"})
        for side in ("a", "b"):
            if not _same(_val(rec.get(side)), f[side]["value"]):
                problems.append({"finding_id": fid,
                                 "problem": f"證據數字 {side} 被改成 {_val(rec.get(side))}（應為 {f[side]['value']}）"})
    return _r(bool(problems), "交叉驗證疑點沒有完整寫進第 6 段或證據數字被改：" +
              "；".join(f"{p['finding_id']} {p['problem']}" for p in problems),
              "high／medium 疑點都已寫進第 6 段，證據數字一致",
              {"required": [f["finding_id"] for f in required], "addressed": sorted(addressed), "problems": problems})


def _interested(ctx: Ctx):
    return ctx.borrower.get("bank_interested_party")


def rule_c04(ctx: Ctx):
    ip = _interested(ctx)
    loan_value = int((ctx.r["collateral"] or {}).get("collateral_loan_value") or 0)
    fail = bool(ip) and (not ctx.secured or loan_value < ctx.amount)
    why = "無擔保授信" if not ctx.secured else f"擔保放款值 {loan_value:,} 元不足額度 {ctx.amount:,} 元"
    return _r(fail, f"借戶為本行利害關係人（{(ip or {}).get('relation', '')}），不得承作{why}；可請客戶提供十足擔保，或改由其他銀行承作",
              "非利害關係人，或已提供十足擔保",
              {"interested_party": ip, "secured": ctx.secured, "collateral_loan_value": loan_value, "amount": ctx.amount})


def rule_c05(ctx: Ctx):
    ip = _interested(ctx)
    fail = bool(ip) and ctx.secured
    band = list((ctx.r["score"] or {}).get("rate_band") or [])
    terms_band = list(ctx.terms.get("rate_band") or band)
    threshold = int(ctx.policy.get("interested_party_board_threshold", 10_000_000))
    board = ctx.amount >= threshold
    rate_ok = bool(band and terms_band and terms_band[0] is not None and band[0] is not None
                   and terms_band[0] >= band[0])
    msg = (f"利害關係人擔保授信：條件不得優於同類授信對象，利率不得低於同評等區間下限 {band[0] if band else '—'}%"
           + ("；額度達 " + f"{threshold:,}" + " 元，需董事會決議" if board else "")
           + ("" if rate_ok else "；目前建議利率低於區間下限") + "。請在報告說明")
    return _r(fail, msg, "非利害關係人擔保授信",
              {"interested_party": ip, "rating_rate_band": band, "terms_rate_band": terms_band,
               "rate_not_lower": rate_ok, "board_resolution_required": board, "board_threshold": threshold})


def rule_c06(ctx: Ctx):
    rel = ctx.r["related"] or {}
    bad = [c for c in rel.get("checks") or [] if not c.get("ok")]
    return _r(bool(bad), "超過授信限額：" + "；".join(f"{c.get('label', c['kind'])} {c['total_with_case']:,} 元 > 上限 {c['limit']:,} 元"
                                                for c in bad),
              "同一人、同一關係人、同一關係企業授信總餘額（含本案）都在上限內", {"checks": rel.get("checks"), "over": bad})


def rule_c07(ctx: Ctx):
    code = ctx.case.get("purpose_code")
    text = str(ctx.case.get("purpose_text") or "")
    hits = []
    for p in ctx.policy.get("forbidden_purposes") or []:
        if code == p["code"] or any(k in text for k in p.get("keywords") or []):
            hits.append({"code": p["code"], "label": p["label"]})
    return _r(bool(hits), f"資金用途屬禁止用途：{'、'.join(h['label'] for h in hits)}", "資金用途不在禁止清單",
              {"purpose_code": code, "purpose_text": text, "hits": hits})


def rule_c08(ctx: Ctx):
    if ctx.case.get("facility_type") != "working_capital":
        return _r(False, "", "非週轉金授信，不檢查", {"facility_type": ctx.case.get("facility_type")})
    cap = int((ctx.r["need"] or {}).get("wc_cap") or 0)
    warn_r = float(ctx.policy.get("wc_warn_ratio", 1.2))
    block_r = float(ctx.policy.get("wc_block_ratio", 1.5))
    ratio = round(ctx.amount / cap, 4) if cap else None
    ev = {"amount": ctx.amount, "wc_cap": cap, "ratio": ratio, "warn_ratio": warn_r, "block_ratio": block_r}
    if ratio is None:
        return _r(True, f"週轉金建議上限為 0，建議額度 {ctx.amount:,} 元沒有營運週轉金需求支持", "", ev, BLOCK)
    if ratio > block_r:
        return _r(True, f"建議額度 {ctx.amount:,} 元是週轉金建議上限 {cap:,} 元的 {ratio:.0%}，超過 {block_r:.0%}；請調降額度",
                  "", ev, BLOCK)
    if ratio > warn_r:
        return _r(True, f"建議額度 {ctx.amount:,} 元是週轉金建議上限 {cap:,} 元的 {ratio:.0%}，超過 {warn_r:.0%}，請說明理由",
                  "", ev, WARN)
    return _r(False, "", f"建議額度在週轉金建議上限的 {ratio:.0%}（≤ {warn_r:.0%}）", ev)


def rule_c09(ctx: Ctx):
    need = ctx.r["need"] or {}
    rev = int(need.get("latest_revenue") or 0)
    total = int(need.get("bank_loans_total") or 0) + int(need.get("other_loans_total") or 0) + ctx.amount
    ltr = round(total / rev, 4) if rev else None
    limit = float(ctx.policy.get("max_loan_to_revenue", 0.4))
    fail = ltr is None or ltr > limit
    return _r(fail, f"營授比（含他行與本案）{'—' if ltr is None else f'{ltr:.1%}'} 超過上限 {limit:.0%}，請說明",
              f"營授比 {ltr:.1%} 在上限 {limit:.0%} 以內" if ltr is not None else "",
              {"total_credit_incl_other_banks": total, "latest_revenue": rev, "loan_to_revenue": ltr, "limit": limit})


def rule_c10(ctx: Ctx):
    jcic = (ctx.r["external"] or {}).get("jcic") or {}
    rp = jcic.get("responsible_person") or {}
    ev = {"rejected_account": bool(jcic.get("rejected_account")), "overdue_12m": jcic.get("overdue_12m", 0),
          "bounced_checks_12m": jcic.get("bounced_checks_12m", 0),
          "responsible_person": {"overdue_12m": rp.get("overdue_12m", 0),
                                 "bounced_checks_12m": rp.get("bounced_checks_12m", 0), "note": rp.get("note")}}
    if jcic.get("rejected_account"):
        return _r(True, "借戶為拒絕往來戶（模擬聯徵），不能承作", "", ev, BLOCK)
    parts = []
    if jcic.get("overdue_12m") or jcic.get("bounced_checks_12m"):
        parts.append(f"企業近 12 個月逾期 {jcic.get('overdue_12m', 0)} 次、退票 {jcic.get('bounced_checks_12m', 0)} 張")
    if rp.get("overdue_12m") or rp.get("bounced_checks_12m"):
        parts.append(f"負責人近 12 個月逾期 {rp.get('overdue_12m', 0)} 次、退票 {rp.get('bounced_checks_12m', 0)} 張"
                     f"（{rp.get('note', '')}）")
    return _r(bool(parts), "聯徵有負面紀錄：" + "；".join(parts) + "，請在報告說明", "聯徵近 12 個月無逾期、退票、拒絕往來",
              ev, WARN if parts else None)


def rule_c11(ctx: Ctx):
    rating = (ctx.r["score"] or {}).get("rating")
    expected = approval_level(ctx.policy, ctx.amount, ctx.secured, rating)
    stated = ctx.terms.get("approval_level")
    others = [n for n in level_names(ctx.policy) if n != expected]
    wrong = {sid: [n for n in others if n in text] for sid, text in ctx.sections.items()}
    wrong = {k: v for k, v in wrong.items() if v}
    problems = []
    if stated != expected:
        problems.append(f"授信條件寫的核決層級是「{stated}」，依 KB-CR-04 應為「{expected}」")
    if wrong:
        problems.append("段落提到其他核決層級：" + "；".join(f"{k} {'、'.join(v)}" for k, v in wrong.items()))
    return _r(bool(problems), "；".join(problems), f"核決層級「{expected}」與 KB-CR-04 一致",
              {"expected": expected, "stated": stated, "amount": ctx.amount, "secured": ctx.secured, "rating": rating,
               "sections_with_other_levels": wrong})


def rule_c12(ctx: Ctx):
    qs = ctx.ci.get("review_questions") or []
    open_high = [q.get("question_id") for q in qs if q.get("severity") == "high" and not q.get("answered")]
    return _r(bool(open_high), f"AI 審查員的 high 問題還沒由 RM 回覆：{'、'.join(map(str, open_high))}",
              "還沒有審查題目" if not qs else "high 問題都已由 RM 回覆",
              {"question_count": len(qs), "open_high": open_high})


def facts_for(ctx: Ctx) -> list[float]:
    numeric_policy = {k: v for k, v in ctx.policy.items() if k not in ("banned_phrases", "ai_disclaimer")}
    return collect_facts([ctx.ci.get("facts") or [], [ctx.r[k] for k in RESULT_KEYS], numeric_policy])


def rule_c13(ctx: Ctx):
    facts = facts_for(ctx)
    bad = {}
    for sid, text in ctx.sections.items():
        miss = untraced_numbers(text, facts)
        if miss:
            bad[sid] = miss
    return _r(bool(bad), "段落有找不到出處的數字（" + "；".join(f"{k}：{'、'.join(v)}" for k, v in bad.items()) +
              "），請改用工具算出的值或刪除", "段落數字都能追溯到工具結果", {"untraced": bad})


def _squash(s: str) -> str:
    return re.sub(r"\s+", "", s or "")


def rule_c14(ctx: Ctx):
    hits = []
    for where, text in [("cover", ctx.cover), *ctx.sections.items()]:
        for h in banned_hits(text, ctx.policy):
            hits.append({"location": where, "phrase": h["phrase"], "context": h["context"]})
    disclaimer = str(ctx.policy.get("ai_disclaimer") or "")
    no_disclaimer = bool(disclaimer) and _squash(disclaimer) not in _squash(ctx.cover)
    unmasked = {where: len(UNMASKED_RE.findall(text)) for where, text in [("cover", ctx.cover), *ctx.sections.items()]
                if UNMASKED_RE.search(text)}
    parts = []
    if hits:
        parts.append(f"出現禁用語：{'、'.join(sorted({h['phrase'] for h in hits}))}（AI 不做授信決定）")
    if no_disclaimer:
        parts.append("封面缺少 AI 輔助聲明")
    if unmasked:
        parts.append(f"有未遮罩的身分證字號或統編：{'、'.join(unmasked)}")
    return _r(bool(parts), "；".join(parts), "沒有禁用語、封面有 AI 輔助聲明、個資已遮罩",
              {"hits": hits, "disclaimer_present": not no_disclaimer, "disclaimer": disclaimer, "unmasked": unmasked})


def rule_c15(ctx: Ctx):
    coll = ctx.r["collateral"] or {}
    sme = coll.get("sme") or {}
    requested = bool(ctx.case.get("sme_guarantee_requested"))
    fail = requested and not sme.get("eligible")
    return _r(fail, f"申請信保但借戶不符合中小企業認定：{sme.get('reason', '')}",
              "未申請信保" if not requested else "申請信保，借戶符合中小企業認定",
              {"sme_guarantee_requested": requested, "sme": sme})


# rule_id → (標題, 預設嚴重度, 依據文件, 函式)；R-C08、R-C10 依情況回 BLOCK 或 WARN
RULES: dict[str, tuple[str, str, list[str], Callable[[Ctx], tuple]]] = {
    "R-C01": ("應備文件齊全", BLOCK, ["KB-CR-03", "KB-CR-02"], rule_c01),
    "R-C02": ("總授信達 3,000 萬要有會計師查核報告", BLOCK, ["KB-CR-03", "KB-REG-06"], rule_c02),
    "R-C03": ("交叉驗證疑點寫進第 6 段且證據未被改", BLOCK, ["KB-CR-02", "KB-REG-07"], rule_c03),
    "R-C04": ("利害關係人不得無擔保授信", BLOCK, ["KB-CR-05", "KB-REG-05"], rule_c04),
    "R-C05": ("利害關係人擔保授信條件不得優於同類對象", WARN, ["KB-CR-05", "KB-REG-05"], rule_c05),
    "R-C06": ("同一人、同一關係人、同一關係企業授信限額", BLOCK, ["KB-CR-05", "KB-REG-05"], rule_c06),
    "R-C07": ("資金用途不在禁止清單", BLOCK, ["KB-CR-06"], rule_c07),
    "R-C08": ("週轉金額度不超過營運週轉金需求", WARN, ["KB-CR-06", "KB-REG-07"], rule_c08),
    "R-C09": ("營授比不超過上限", WARN, ["KB-CR-06"], rule_c09),
    "R-C10": ("聯徵：拒絕往來、退票、逾期", WARN, ["KB-CR-02", "KB-REG-06"], rule_c10),
    "R-C11": ("核決層級與核決權限表一致", BLOCK, ["KB-CR-04"], rule_c11),
    "R-C12": ("AI 審查員的 high 問題都已由 RM 回覆", BLOCK, ["KB-CR-01"], rule_c12),
    "R-C13": ("數字可追溯", BLOCK, ["KB-CR-01"], rule_c13),
    "R-C14": ("禁用語、AI 聲明與個資遮罩", BLOCK, ["KB-CR-01"], rule_c14),
    "R-C15": ("申請信保要符合中小企業認定", WARN, ["KB-CR-07"], rule_c15),
}


def check_credit_compliance(ci: dict, store: CreditStore) -> dict:
    ctx = Ctx(ci, store)
    results = []
    for rule_id, (title, severity, basis, fn) in RULES.items():
        try:
            fail, message, evidence, sev = fn(ctx)
        except Exception as e:  # 規則本身出錯：當作 BLOCK，畫面看得到原因，不能送審
            fail, message, evidence, sev = True, f"檢查時發生錯誤：{e}", {"error": type(e).__name__}, BLOCK
        results.append({"rule_id": rule_id, "title": title, "severity": sev or severity,
                        "status": "fail" if fail else "pass", "message": message, "evidence": evidence,
                        "basis": list(basis)})
    blocks = [r["rule_id"] for r in results if r["status"] == "fail" and r["severity"] == BLOCK]
    warns = [r["rule_id"] for r in results if r["status"] == "fail" and r["severity"] == WARN]
    return mask_obj({
        "rule_version": store.policy.get("version"),
        "checked_at": ci.get("checked_at") or datetime.now().astimezone().isoformat(timespec="seconds"),
        "case_id": ctx.case_id, "customer_id": ctx.case.get("customer_id"), "as_of": store.as_of,
        "amount": ctx.amount, "results": results,
        "block_count": len(blocks), "warn_count": len(warns), "blocks": blocks, "warns": warns,
    })
