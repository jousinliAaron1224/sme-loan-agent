"""授信報告的引導式工作頁（流程 A，企金 RM；F-291，README 23.3 第 7.2 節）。

只做「步驟定義＋把事件轉成既有工具的呼叫」，不複製引擎邏輯：AI 先跑的都是 `app/tools/` 既有工具
（get_credit_case、check_documents、cross_validate、propose_terms、write_section、check_credit_compliance、
request_ai_review、submit_credit_case…），結果照舊存在 agent session 的 `CreditReport`，所以審查部清單、
稽核紀錄、`/api/credit/reports/...` 都照用。共用狀態機在 `app/guided/engine.py`，這裡是 `FLOW = CreditFlow()`。

步驟（labels.STEPS["credit"]）：documents 文件齊備 → external 外部查核 → doubts 疑點確認 → terms 額度與條件
→ review 審查員提問 → submit 報告確認與送審。
- on_event（field／select／answer／accept／reject）只改 ctx、呼叫純程式工具，不呼叫模型（鐵律 35）。
- 句型在 `llm/providers/mock_guided.py` 的授信段落與 `credit/guided_mock.py`（疑點問句、預備回覆）。
- 報告段落沿用 `mock_credit.CreditScript.section_text` 的模板（數字來自工具結果，過數字追溯 R-C13）。鐵律編號照變更文件：34 不顯示程式碼、35 步驟由人推進。
"""
from __future__ import annotations

import math
from typing import Any, Iterator

from ..guided.engine import BaseFlow, GuidedError, Task
from ..guided.texts import script as _script

mock_guided = _script()  # 固定文字劇本（不呼叫模型；經 app/guided/texts.py 取用）
from . import guided_mock as M
from . import workbench as cw

WORKFLOW_ID = "credit_memo"
FIRST_WRITE = ("c1_summary", "c2_borrower", "c3_business", "c4_financials", "c5_relationship", "c6_findings",
               "c7_need", "c8_repayment", "c10_score", "c11_risks", "c12_terms")
AFTER_REVIEW_WRITE = ("c6_findings", "c11_risks", "c12_terms")
STEP_BASIS = {
    "documents": ["KB-CR-03"], "external": ["KB-CR-02", "KB-CR-05"], "doubts": ["KB-CR-02"],
    "terms": ["KB-CR-06", "KB-CR-07", "KB-CR-08"], "review": ["KB-CR-01", "KB-CR-04"], "submit": ["KB-CR-01"],
}


# ---------------------------------------------------------------- 小工具
def _wan(x: Any) -> str:
    v = (x or 0) / 10_000
    return f"{v:,.0f} 萬" if abs(v) >= 100 or float(v).is_integer() else f"{v:,.1f} 萬"


def _pct(x: Any) -> str:
    return "—" if x is None else f"{abs(x) * 100:.0f}%"


def _sessions():
    from ..main import sessions
    return sessions


def _ctx(ctx: dict):
    from ..tools.registry import ToolContext
    return ToolContext(store=None, customer_id=ctx["case_id"], session=ctx["session"])


def _call(ctx: dict, name: str, args: dict | None = None) -> dict:
    from ..tools.registry import load_tools
    res = load_tools()[name].handler(dict(args or {}), _ctx(ctx))
    return {k: v for k, v in res.items() if k != "_events"}


def _report(ctx: dict):
    return ctx["session"].proposal


def _res(ctx: dict, tool: str) -> dict:
    r = _report(ctx)
    return (r.results.get(tool) if r is not None else None) or {}


def _basis(codes: list[str]) -> list[dict]:
    return [{"code": c, "title": M.KB_TITLES.get(c, c), "doc_id": c} for c in codes]


# ---------------------------------------------------------------- 「AI 做了什麼」的結果句（labels 會在前面加中文工具名）
def _did(tool: str, res: dict) -> str:
    if tool == "get_credit_case":
        c = res.get("case") or {}
        return f"{c.get('purpose_text', '')}，申請 {_wan(c.get('requested_amount'))}元，{c.get('tenor_months')} 個月"
    if tool == "get_borrower_profile":
        return f"{res.get('industry_label', '')}，員工 {res.get('employees')} 人" + ("；屬本行利害關係人" if res.get("is_interested_party") else "")
    if tool == "check_documents":
        req, miss = len(res.get("required") or []), len(res.get("missing") or [])
        return f"應備 {req} 份，已收 {req - miss} 份" + (f"，缺 {miss} 份" if miss else "")
    if tool == "get_external_checks":
        w = res.get("warnings") or []
        return "拒絕往來戶" if res.get("stop") else (f"{len(w)} 項提醒" if w else "無退票、訴訟與裁罰紀錄")
    if tool == "analyze_financials":
        y = (res.get("years") or [{}])[-1]
        return f"{y.get('year')} 年流動比率 {y.get('current_ratio')}、負債比 {_pct(y.get('debt_ratio'))}"
    if tool == "analyze_bank_relationship":
        return f"2025 年本行入帳 {_wan(res.get('inflow_2025'))}元"
    if tool == "cross_validate":
        return f"high {res.get('high_count', 0)} 項、medium {res.get('medium_count', 0)} 項"
    if tool == "estimate_credit_need":
        return f"營運週轉金需求 {_wan(res.get('wc_need'))}元，建議上限 {_wan(res.get('wc_cap'))}元"
    if tool == "evaluate_collateral":
        if res.get("secured"):
            return f"擔保品放款值 {_wan(res.get('collateral_loan_value'))}元"
        if res.get("sme_guarantee_requested"):
            return f"信保 {_pct(res.get('guarantee_ratio'))}，保證金額 {_wan(res.get('guaranteed_amount'))}元"
        return "無擔保品、未申請信保"
    if tool == "score_credit":
        return f"5P 總分 {res.get('total')}，內部評等 {res.get('rating')}"
    if tool == "propose_terms":
        return f"額度 {_wan(res.get('amount'))}元，{len(res.get('conditions') or [])} 項條件，{res.get('approval_level', '')}"
    if tool == "search_bank_docs":
        return f"找到 {len(res.get('passages') or [])} 段相關內規"
    if tool == "check_credit_compliance":
        return f"第 {res.get('round')} 輪：BLOCK {res.get('block_count', 0)} 項、WARN {res.get('warn_count', 0)} 項"
    if tool == "request_ai_review":
        return f"提出 {len(res.get('questions') or [])} 題，high {res.get('high_count', 0)} 題"
    if tool == "update_credit_case":
        return "改為十足擔保（定存質押）"
    return ""


# ---------------------------------------------------------------- 段落文字（沿用 mock_credit 的模板）
def _section_text(ctx: dict, sid: str, warns: list[str] | None = None, extra: str = "") -> tuple[str, list[str]]:
    from ..llm.providers.mock_credit import CreditScript

    class _Texts(CreditScript):
        def __init__(self, results: dict):  # 不讀對話，直接讀報告裡的工具結果
            self._results = results

        def last(self, name: str) -> dict:
            return self._results.get(name) or {}

        def citation(self, prefer: str = "") -> str:
            return ""

    r = _report(ctx)
    results = dict(r.results)
    results["get_credit_case"] = {**(results.get("get_credit_case") or {}), "case": r.effective_case()}
    results["check_credit_compliance"] = r.latest_check or {}
    return _Texts(results).section_text(sid, warns or [], extra)


def _write(ctx: dict, sids: tuple[str, ...], warns: list[str] | None = None, extra: dict | None = None) -> str:
    for sid in sids:
        text, addresses = _section_text(ctx, sid, warns if sid == "c13_compliance" else None, (extra or {}).get(sid, ""))
        res = _call(ctx, "write_section", {"section_id": sid, "text": text, "addresses": addresses})
        if res.get("status") == "rejected":  # 段落檢查退回：改寫保守版，不重試
            _call(ctx, "write_section", {"section_id": sid, "text": "本段數字見上方表格，文字說明待 RM 補充。",
                                         "addresses": addresses})
    return f"完成 {len(sids)} 段"


def _check(ctx: dict) -> str:
    """合規檢查；有未說明的 WARN 就寫第 13 段再檢查一次（同既有劇本）。"""
    res = _call(ctx, "check_credit_compliance")
    r = _report(ctx)
    if not res.get("block_count") and r.unaddressed_warns():
        _write(ctx, ("c13_compliance",), warns=r.unaddressed_warns())
        res = _call(ctx, "check_credit_compliance")
    return _did("check_credit_compliance", res)


def _suggested_amount(case: dict, need: dict) -> int:
    """AI 預選額度：申請額度超過週轉金上限 1.5 倍（R-C08 BLOCK）時，改成上限的 1.1 倍取整到 10 萬（同既有劇本）。"""
    requested = int(case.get("requested_amount") or 0)
    cap = need.get("wc_cap") or 0
    if cap > 0 and requested > cap * 1.5:
        amount = int(math.floor(cap * 1.1 / 100_000) * 100_000)
        if amount > 0:
            return amount
    return requested


def _doubts(ctx: dict) -> list[dict]:
    return [f for f in _res(ctx, "cross_validate").get("findings", []) if f.get("severity") in ("high", "medium")]


def _doubt_q(f: dict) -> dict:
    a, b = f.get("a") or {}, f.get("b") or {}
    kw = {"year": str(f.get("period", ""))[:4], "diff_pct": _pct(f.get("diff_pct")), "a_pct": _pct(a.get("value")),
          "b_pct": _pct(b.get("value")), "b_dir": "減少" if (b.get("value") or 0) < 0 else "增加",
          "a_val": a.get("value"), "b_val": b.get("value"), "title": f.get("title", "")}
    tpl = M.FINDING_QUESTIONS.get(f["finding_id"], "{title}有差異，原因？")
    return {"key": f["finding_id"], "question": tpl.format(**kw),
            "choices": list(M.FINDING_OPTIONS.get(f["finding_id"], M.DEFAULT_FINDING_OPTIONS)) + [M.SELF_FILL]}


def _review_qs(ctx: dict) -> list[dict]:
    r = _report(ctx)
    qs = sorted(r.review_questions, key=lambda q: {"high": 0, "medium": 1, "low": 2}.get(q["severity"], 3))
    return [{"key": q["question_id"], "question": q["question"] + ("（重要）" if q["severity"] == "high" else ""),
             "answer": q.get("answer") or "",
             "choices": list(M.REVIEW_OPTIONS.get(q.get("finding_id") or q.get("section_id"), M.DEFAULT_REVIEW_OPTIONS)),
             } for q in qs]


def _answer_review(ctx: dict, qid: str, answer: str) -> None:
    """跟 POST /api/credit/reports/{id}/review/{qid}/answer 同一套：寫回覆、稽核、重跑合規（R-C12）。"""
    from ..api_credit import _recheck
    from ..auth.deps import actor_of
    from ..wealth import audit
    r = _report(ctx)
    if r.locked:
        raise GuidedError("授信報告已送審，不能再修改")
    q = next((x for x in r.review_questions if x["question_id"] == qid), None)
    if q is None:
        raise GuidedError("沒有這一題")
    name, uid = actor_of(getattr(ctx["session"], "actor", None), r.rm_name)
    q["answer"], q["answered_at"], q["answered_by"] = answer, audit.now_text(), name
    audit.append(name, "answer_review", r.report_id, {"question_id": qid, "severity": q["severity"]}, actor_id=uid)
    _recheck(ctx["session"], "RM 回覆審查員")
    r.refresh_generated()


class CreditFlow(BaseFlow):
    module = "credit"
    final_label = "送審查部"

    # ── 資料 ──
    def load(self, subject_id: str, user: dict) -> dict:
        cw.credit_store().case(subject_id)   # 找不到 → CreditError（ValueError）；下面轉 KeyError
        session = _sessions().create(subject_id, WORKFLOW_ID)
        session.actor = user
        return {"case_id": subject_id, "session": session, "role": (user or {}).get("role"), "amount": 0,
                "amount_by": "", "commitments": None, "doubt_answers": {}, "notice": "", "closed": False}

    def title(self, ctx: dict) -> str:
        r = _report(ctx)
        return f"{ctx['case_id']}・{r.borrower_name}" if r is not None else ctx["case_id"]

    # ── AI 先跑 ──
    def prepare(self, step: str, ctx: dict) -> Iterator[Task]:
        def tool(name: str, args: dict | None = None, after=None):
            def fn() -> str:
                res = _call(ctx, name, args() if callable(args) else args)
                if after:
                    after(res)
                return _did(name, res)
            return Task(name, fn, basis=_basis(STEP_BASIS[step]) if name == first else [])

        first = None
        if step == "documents":
            first = "check_documents"
            yield tool("get_credit_case")
            yield tool("get_borrower_profile")
            yield tool("check_documents")
        elif step == "external":
            first = "get_external_checks"
            yield tool("get_external_checks")
        elif step == "doubts":
            first = "cross_validate"
            yield tool("analyze_financials")
            yield tool("analyze_bank_relationship")
            yield tool("cross_validate")
        elif step == "terms":
            first = "propose_terms"
            yield tool("estimate_credit_need")
            yield tool("evaluate_collateral")
            yield tool("score_credit")

            def preset() -> dict:
                if ctx["amount_by"] != "rm":
                    ctx["amount"] = _suggested_amount(_report(ctx).effective_case(), _res(ctx, "estimate_credit_need"))
                if ctx["commitments"] is None:
                    ids = {f["finding_id"] for f in _res(ctx, "cross_validate").get("findings", [])}
                    ctx["commitments"] = list(M.COMMITMENTS[:2]) if ids & set(M.COMMIT_TRIGGERS) else []
                return {"amount": ctx["amount"], "conditions": ctx["commitments"]}
            yield tool("propose_terms", preset)
        elif step == "review":
            first = "check_credit_compliance"
            yield tool("propose_terms", lambda: {"amount": ctx["amount"], "conditions": ctx["commitments"] or []})
            yield Task("search_bank_docs", lambda: _search(ctx), basis=[])
            yield Task("write_credit_section", lambda: _write(ctx, FIRST_WRITE), activity=f"共 {len(FIRST_WRITE)} 段")
            yield Task("check_credit_compliance", lambda: _check(ctx), basis=_basis(STEP_BASIS[step]))
            yield Task("request_ai_review", lambda: _review(ctx))
        elif step == "submit":
            def rewrite() -> str:
                answers = [q.get("answer") for q in _report(ctx).review_questions if q.get("answer")]
                extra = {"c6_findings": "RM 查證回覆：" + "；".join(a.strip() for a in answers[:2])} if answers else {}
                return _write(ctx, AFTER_REVIEW_WRITE, extra=extra)
            yield Task("write_credit_section", rewrite, activity="依回覆更新第 6、11、12 段")
            yield Task("check_credit_compliance", lambda: _check(ctx), basis=_basis(STEP_BASIS[step]))

    # ── 每一步的內容 ──
    def stop(self, step: str, ctx: dict):
        r = _report(ctx)
        if ctx["closed"]:
            return (M.STOP_REASONS["returned"], [{"label": "重新開始", "event": "restart", "value": {}}])
        if r is None:
            return None
        if step == "documents":
            miss = _res(ctx, "check_documents").get("missing") or []
            if miss:
                reason = M.STOP_REASONS["docs_missing"].format(n=len(miss), names="、".join(m.get("name") or m["code"] for m in miss))
                return (reason, [{"label": "產生補件通知", "event": "select", "value": {"action": "notice"}},
                                 {"label": "退回申請", "event": "reject", "value": {}}])
        if step == "external":
            if _res(ctx, "get_external_checks").get("stop"):
                return (M.STOP_REASONS["rejected_account"], [{"label": "退回申請", "event": "reject", "value": {}}])
            if _res(ctx, "get_borrower_profile").get("is_interested_party") and not r.effective_case().get("secured"):
                return (M.STOP_REASONS["interested_unsecured"],
                        [{"label": "改為十足擔保（定存質押）", "event": "accept", "value": {"choice": "secured"}},
                         {"label": "退回申請", "event": "reject", "value": {}}])
        # 第五份 F-350：合規 BLOCK 不再停在步驟 5／6，改由送出那一步的 blockers 擋（一句中文＋前往處理）
        return None

    def can_next(self, step: str, ctx: dict) -> bool:
        r = _report(ctx)
        # 第五份 F-350：疑點、審查員提問沒回覆不擋「下一步」（列進最後一步的 todo／blockers）
        if step == "terms":
            return int(ctx["amount"] or 0) > 0
        if step == "submit":
            return r is not None and not r.submit_problems()
        return True

    # ── 第五份 F-350：最後一步彙總與關卡 ──
    def blockers(self, ctx: dict) -> list[dict]:
        """送出還會擋的（送審 API 的 submit_problems 照舊檢查，這裡把它翻成一句中文＋前往處理）。
        超過核決權限／額度上限等合規 BLOCK → 額度與條件；重要審查提問未回覆（R-C12）→ 審查員提問。
        利害關係人照舊停在步驟 2（stop）。"""
        r = _report(ctx)
        if r is None or r.locked:
            return []
        out = []
        blocks = [b for b in (r.latest_check or {}).get("blocks", []) if b != "R-C12"]
        if blocks:
            out.append({"text": M.STOP_REASONS["compliance_block"], "step": "terms"})
        high = r.unanswered_high()
        if high:
            out.append({"text": f"還有 {len(high)} 題重要審查提問沒有回覆", "step": "review"})
        if not out and r.submit_problems():
            out.append({"text": "報告需要重新檢查，請回到審查員提問再按下一步", "step": "review"})
        return out

    def todo(self, ctx: dict) -> list[dict]:
        out = [{"text": f"疑點未確認：{_doubt_q(f)['question']}", "step": "doubts"}
               for f in _doubts(ctx) if not str(ctx["doubt_answers"].get(f["finding_id"], "")).strip()]
        r = _report(ctx)
        if r is not None:
            n = sum(1 for q in r.review_questions if q["severity"] != "high" and not q.get("answer"))
            if n:
                out.append({"text": f"還有 {n} 題審查提問沒有回覆", "step": "review"})
        return out

    def bulk(self, step: str, ctx: dict) -> bool:
        if step == "doubts":
            return any(not str(ctx["doubt_answers"].get(f["finding_id"], "")).strip() for f in _doubts(ctx))
        if step == "review":
            r = _report(ctx)
            return r is not None and not r.locked and any(not q.get("answer") for q in r.review_questions)
        return False

    def accept_all(self, step: str, ctx: dict) -> None:
        """「全部採用建議」：疑點、審查員提問還沒回覆的，都用第一個預備回覆（依建議）；跟逐題按選項同一條路（稽核照記）。"""
        if step == "doubts":
            for f in _doubts(ctx):
                if not str(ctx["doubt_answers"].get(f["finding_id"], "")).strip():
                    q = _doubt_q(f)
                    _answer(ctx, "doubts", q["key"], q["choices"][0])
        elif step == "review":
            for q in _review_qs(ctx):
                if not q["answer"]:
                    _answer(ctx, "review", q["key"], q["choices"][0])

    def inputs(self, step: str, ctx: dict) -> Any:
        r = _report(ctx)
        secured = bool(r.effective_case().get("secured")) if r is not None else False
        chain = {
            "documents": (),
            "external": (secured,),
            "doubts": (secured, tuple(sorted(ctx["doubt_answers"].items()))),
        }
        chain["terms"] = chain["doubts"] + (int(ctx["amount"] or 0), tuple(ctx["commitments"] or []))
        chain["review"] = chain["terms"]
        chain["submit"] = chain["terms"] + (tuple(q.get("answer") or "" for q in (r.review_questions if r else [])),)
        return chain.get(step)

    def summary(self, step: str, ctx: dict) -> str:
        return _summary(step, ctx)

    def components(self, step: str, ctx: dict) -> list:
        return _components(step, ctx)

    # ── 對話 ──
    def say(self, step: str, ctx: dict) -> tuple[str, list[str]]:
        stop = self.stop(step, ctx)
        key = step
        if stop:
            key = {"documents": "documents_missing", "external": "external_stop"}.get(step, "compliance_block")
            if ctx["closed"]:
                key = "returned"
        fmt = _fmt(step, ctx)
        text, options = mock_guided.say("credit", key, fmt)
        if step == "doubts" and not stop:
            ds = _doubts(ctx)
            if ds:
                q = _doubt_q(ds[0])
                text, options = q["question"], q["choices"][:3]
            else:
                text, options = mock_guided.say("credit", "doubts_none", fmt)
        if step == "external" and stop and _res(ctx, "get_external_checks").get("stop"):
            text, options = mock_guided.say("credit", "external_rejected", fmt)
        return text, options

    def recap(self, step: str, ctx: dict) -> str:
        return mock_guided.recap("credit", step, {"summary": _summary(step, ctx)})

    def answer(self, text: str, ctx: dict) -> str:
        return mock_guided.credit_answer(text, {"wc_cap": f"{_wan(_res(ctx, 'estimate_credit_need').get('wc_cap'))}元"})

    # ── 事件（不呼叫模型）──
    def on_event(self, event: str, value: dict, ctx: dict) -> None:
        r = _report(ctx)
        if r is not None and r.locked:
            raise GuidedError("授信報告已送審，不能再修改")
        if ctx["closed"]:
            raise GuidedError("本案已退回申請；請按「重新開始」")
        step = _at(ctx)
        if event == "reject":
            ctx["closed"] = True
            return
        if event == "accept":
            if value.get("choice") == "secured":
                _secure(ctx)
            return
        if event == "select" and value.get("action") == "notice":
            _notice(ctx)
            return
        if event == "select" and "option" in value:
            _option(ctx, str(value.get("step") or step), str(value["option"]))
            return
        if event == "field" and value.get("field") == "amount":
            try:
                amount = int(value.get("value"))
            except (TypeError, ValueError) as exc:
                raise GuidedError("額度要是整數（元）") from exc
            if amount <= 0:
                raise GuidedError("額度要大於 0")
            ctx["amount"], ctx["amount_by"] = amount, "rm"
            return
        if event == "select" and value.get("component_id") == "commitments":
            v = value.get("value") or []
            v = v if isinstance(v, list) else [v]
            if any(c not in M.COMMITMENTS for c in v):
                raise GuidedError("承諾條件只能從清單選")
            ctx["commitments"] = [c for c in M.COMMITMENTS if c in v]
            return
        if event == "answer":
            _answer(ctx, value.get("component_id"), str(value.get("key", "")), str(value.get("value", "")))
            return
        raise GuidedError("這一步沒有這個操作")

    def submit(self, ctx: dict) -> str:
        problems = _report(ctx).submit_problems()
        if problems:
            raise GuidedError("不能送審：" + "；".join(problems))
        _call(ctx, "submit_credit_case", {"note": ""})
        return mock_guided.say("credit", "submitted", {})[0]


# ---------------------------------------------------------------- 事件細節
def _at(ctx: dict) -> str:
    return ctx.get("_at", "")


def _secure(ctx: dict) -> None:
    cols = _res(ctx, "get_credit_case").get("available_collaterals") or []
    td = [c["collateral_id"] for c in cols if c.get("type") == "定存單"] or [c["collateral_id"] for c in cols[:1]]
    if not td:
        raise GuidedError("這個借戶沒有可用的擔保品")
    _call(ctx, "update_credit_case", {"secured": True, "collateral_ids": td, "reason": "RM 選擇改為十足擔保（定存質押）"})


def _notice(ctx: dict) -> None:
    miss = _res(ctx, "check_documents").get("missing") or []
    if not miss:
        raise GuidedError("文件已齊全，不需要補件通知")
    r = _report(ctx)
    ctx["notice"] = M.NOTICE.format(borrower=r.borrower_name, purpose=r.effective_case().get("purpose_text", ""),
                                    items="、".join(m["name"] for m in miss))


def _answer(ctx: dict, component_id: Any, key: str, text: str) -> None:
    text = text.strip()
    if not text or text == M.SELF_FILL:
        raise GuidedError("請填寫回覆內容")
    if component_id == "review" or key.startswith("Q"):
        _answer_review(ctx, key, text)
        return
    if key not in {f["finding_id"] for f in _doubts(ctx)}:
        raise GuidedError("沒有這個疑點")
    ctx["doubt_answers"][key] = text


def _option(ctx: dict, step: str, option: str) -> None:
    """對話選項按鈕（select {option}）：只改 ctx，不推進步驟。"""
    if option in ("改為十足擔保（定存質押）",):
        _secure(ctx)
    elif option == "退回申請":
        ctx["closed"] = True
    elif option == "產生補件通知":
        _notice(ctx)
    elif step == "doubts" and option != M.SELF_FILL:
        pending = [f["finding_id"] for f in _doubts(ctx) if not ctx["doubt_answers"].get(f["finding_id"])]
        if pending:
            ctx["doubt_answers"][pending[0]] = option
    elif step == "review" and option != M.SELF_FILL:
        r = _report(ctx)
        pending = [q["key"] for q in _review_qs(ctx) if not q["answer"]]
        if pending and r is not None:
            _answer_review(ctx, pending[0], option)
    # 其他（開始、採用、送審…）：按鈕只表示同意，推進仍由「下一步」／「送審」按鈕做（鐵律 35）


def _search(ctx: dict) -> str:
    try:
        res = _call(ctx, "search_bank_docs", {"query": "授信 核決權限 利害關係人 週轉金"})
    except Exception:  # 查規定失敗不影響主線（demo 穩定優先）
        return "略過"
    return _did("search_bank_docs", res)


def _review(ctx: dict) -> str:
    r = _report(ctx)
    if (r.latest_check or {}).get("block_count"):
        return "合規檢查有 BLOCK，暫不送審查員"
    return _did("request_ai_review", _call(ctx, "request_ai_review"))


# ---------------------------------------------------------------- 摘要、句型參數、元件
def _ext_result(ctx: dict) -> str:
    n = len(_res(ctx, "get_external_checks").get("warnings") or [])
    return f"{n} 項提醒" if n else "無異常"


def _terms_parts(ctx: dict) -> tuple[str, str, int]:
    t = _res(ctx, "propose_terms")
    months = int(t.get("tenor_months") or 12)
    tenor = f"{months // 12} 年" if months % 12 == 0 else f"{months} 個月"
    return _wan(ctx["amount"] or t.get("amount")), tenor, len(ctx["commitments"] or [])


def _summary(step: str, ctx: dict) -> str:
    r = _report(ctx)
    if r is None:
        return ""
    if step == "documents":
        d = _res(ctx, "check_documents")
        req = len(d.get("required") or [])
        return M.SUMMARIES["docs"].format(received=req - len(d.get("missing") or []), required=req)
    if step == "external":
        return "改為十足擔保（定存質押）" if r.case_override.get("secured") else _ext_result(ctx)
    if step == "doubts":
        n = len(_doubts(ctx))
        return M.SUMMARIES["findings"].format(n=n) if n else M.SUMMARIES["findings_none"]
    if step == "terms":
        amount, tenor, n = _terms_parts(ctx)
        return M.SUMMARIES["terms"].format(amount=amount, tenor=tenor, n=n)
    if step == "review":
        return M.SUMMARIES["review"].format(n=sum(1 for q in r.review_questions if q.get("answer")))
    return r.public()["status_label"] if r.locked else "待送審"


def _fmt(step: str, ctx: dict) -> dict:
    r = _report(ctx)
    out: dict[str, Any] = {"ext_result": _ext_result(ctx)}
    miss = _res(ctx, "check_documents").get("missing") or []
    out.update(n_missing=len(miss), missing_codes="、".join(m["code"] for m in miss),
               missing_names="、".join(m.get("name") or m["code"] for m in miss))
    if step in ("terms", "review", "submit"):
        amount, _, n = _terms_parts(ctx)
        out.update(amount=amount, n_commit=n)
    if r is not None:
        qs = r.review_questions
        out.update(n_q=len(qs), n_high=sum(1 for q in qs if q["severity"] == "high"),
                   blocks="、".join((r.latest_check or {}).get("blocks", [])))
    return out


def _components(step: str, ctx: dict) -> list:
    r = _report(ctx)
    if r is None:
        return []
    if step == "documents":
        d = _res(ctx, "check_documents")
        missing = {m["code"] for m in d.get("missing") or []}
        # 第五份：不顯示文件代碼與說明小字（code、reason 留在工具結果裡）
        items = [{"label": x["name"], "status": "missing" if x["code"] in missing else "ok"} for x in d.get("required") or []]
        comps = [{"type": "checklist", "id": "documents", "data": {"items": items}}]
        if ctx["notice"]:
            comps.append({"type": "doc_preview", "id": "notice",
                          "data": {"title": "補件通知", "sections": [{"key": "notice", "heading": "通知內容", "body": ctx["notice"]}]}})
        return comps
    if step == "external":
        ext = _res(ctx, "get_external_checks")
        jcic = ext.get("jcic") or {}
        rp = jcic.get("responsible_person") or {}
        ip = _res(ctx, "get_borrower_profile").get("is_interested_party")
        secured = r.effective_case().get("secured")
        items = [
            {"label": "聯徵", "light": "red" if jcic.get("rejected_account") else
             ("yellow" if jcic.get("overdue_12m") or rp.get("overdue_12m") else "green"),
             "text": "拒絕往來戶" if jcic.get("rejected_account") else
             f"企業逾期 {jcic.get('overdue_12m', 0)} 次、負責人逾期 {rp.get('overdue_12m', 0)} 次"},
            {"label": "退票", "light": "yellow" if jcic.get("bounced_checks_12m") else "green",
             "text": f"近 12 個月 {jcic.get('bounced_checks_12m', 0)} 張"},
            {"label": "訴訟", "light": "yellow" if ext.get("lawsuits") else "green", "text": f"{len(ext.get('lawsuits') or [])} 件"},
            {"label": "裁罰", "light": "yellow" if ext.get("penalties") else "green", "text": f"{len(ext.get('penalties') or [])} 件"},
            {"label": "利害關係人", "light": ("yellow" if secured else "red") if ip else "green",
             "text": ("是；已改為十足擔保" if secured else "是；不得承作無擔保授信") if ip else "否"},
        ]
        for it in items:   # 第五份：一行「狀態詞＋項目＋結果」，不另外平鋪說明
            it["label"] = f"{it['label']}　{it['text']}"
        return [{"type": "lights", "id": "external", "data": {"items": items}}]
    if step == "doubts":
        items = [{**_doubt_q(f), "answer": ctx["doubt_answers"].get(f["finding_id"], "")} for f in _doubts(ctx)]
        return [{"type": "qa", "id": "doubts", "data": {"items": items}}] if items else []
    if step == "terms":
        need, t = _res(ctx, "estimate_credit_need"), _res(ctx, "propose_terms")
        requested = int(r.effective_case().get("requested_amount") or 0)
        cap = int(need.get("wc_cap") or 0)
        dscr = need.get("dscr")
        fixed = [c for c in t.get("conditions", []) if c not in M.COMMITMENTS]
        return [
            {"type": "slider", "id": "amount", "data": {"key": "amount", "label": "建議額度", "min": 100_000,
                                                         "max": max(requested, int(cap * 1.5)), "step": 100_000,
                                                         "value": int(ctx["amount"] or 0), "unit": "元", "ref": cap}},
            {"type": "calc_card", "id": "calc", "data": {"items": [
                ["合理週轉金需求", f"{_wan(need.get('wc_need'))}元"],
                ["週轉金建議上限", f"{_wan(cap)}元"],
                ["營授比", _pct(need.get("loan_to_revenue"))],
                ["DSCR", f"{dscr} 倍" if dscr else "—", "" if dscr else "短期週轉金，以營運週期內收現還款"],
                ["內部評等", str(_res(ctx, "score_credit").get("rating", "—"))],
                ["核決層級", str(t.get("approval_level", "—"))],
            ] + [["既有條件", c] for c in fixed]}},
            {"type": "choice", "id": "commitments", "data": {"key": "commitments", "label": "承諾條件",
                                                             "options": list(M.COMMITMENTS), "value": list(ctx["commitments"] or []),
                                                             "multi": True}},
        ]
    if step == "review":
        return [{"type": "qa", "id": "review", "data": {"items": _review_qs(ctx)}}]
    if step == "submit":
        check = r.latest_check or {}
        return [
            {"type": "doc_preview", "id": "report", "data": {"title": f"授信報告（{r.public()['status_label']}）", "editable": False,
                                                              "sections": [{"key": sid, "heading": s.title, "body": s.text}
                                                                           for sid, s in r.sections.items() if s.text]}},
            {"type": "lights", "id": "compliance", "data": {"items": [
                {"label": x["title"],   # 第五份：不顯示規則代碼；沒過的說明點開才看
                 "light": "green" if x["status"] == "pass" else ("red" if x["severity"] == "BLOCK" else "yellow"),
                 "text": x["message"], **({"detail": x["message"]} if x["status"] != "pass" and x.get("message") else {})}
                for x in check.get("results", [])
                if not str(x["rule_id"]).startswith("GR-")]}},   # Guardrails 層只在系統狀態看（第 9 節）
        ]
    return []


class _Flow(CreditFlow):
    """記下目前步驟（on_event 的 select {option} 沒帶 step 時用）。"""

    def components(self, step: str, ctx: dict) -> list:
        ctx["_at"] = step
        return super().components(step, ctx)

    def load(self, subject_id: str, user: dict) -> dict:
        from .store import CreditError
        try:
            return super().load(subject_id, user)
        except CreditError as exc:
            raise KeyError(subject_id) from exc


FLOW = _Flow()
