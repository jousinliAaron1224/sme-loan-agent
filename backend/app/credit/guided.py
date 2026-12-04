"""授信報告的引導式工作頁（流程 A，企金 RM；README 變更 2026-12-04 第 7.2 節）。

這個檔只做「步驟定義＋把事件轉成既有工具的呼叫」，不複製引擎邏輯：每一步之前 AI 先跑的都是既有工具
（`app/tools/` 的 get_credit_case、check_documents、cross_validate、propose_terms、write_section、
check_credit_compliance、request_ai_review、submit_credit_case…），結果照舊存在 session 的 `CreditReport`，
所以審查部清單、稽核紀錄、`/api/credit/reports/...` 都照用。

步驟：1 文件齊備 → 2 外部查核 → 3 疑點確認 → 4 額度與條件 → 5 審查員提問 → 6 報告確認與送審。
事件：next｜back｜goto｜field｜select｜answer｜accept｜reject｜submit｜restart（第 8.2 節）。
- field、select、goto、back 不呼叫模型、不新增對話（鐵律 35）；next／accept 只新增一則 Agent 訊息。
- 步驟只會因行員事件從「目前」變「完成」；送出要帶 confirm（T-HN-159）。
- mock 劇本句型在 `credit/guided_mock.py`；段落文字沿用 `mock_credit.CreditScript.section_text` 的模板（數字來自工具結果）。

狀態格式：**暫時版，待對齊 S0 的 `backend/app/guided/types.py`**（第 8.1 節的欄位都有：module、subject_id、steps[]、
progress[]、chat[]、focus、confirm；另外多 report_id、closed、review_actions）。進度軸中文名稱也先放這裡（LABELS），
S0 的 `guided/labels.py` 合併後改用那份。
"""
from __future__ import annotations

import copy
import math
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Iterator

from ..bank.store import BankError
from . import guided_mock as M
from . import workbench as cw

MODULE = "credit"
WORKFLOW_ID = "credit_memo"
STATUSES = ("current", "done", "stale", "locked", "stopped")
EVENTS = ("next", "back", "goto", "field", "select", "answer", "accept", "reject", "submit", "restart")
NO_MODEL_EVENTS = ("field", "select", "goto", "back")
DECISION_ROLES = ("credit_reviewer", "credit_dept", "admin")   # 審查部（跟 api_credit 的 CREDIT_DECISION_ROLES 對齊，階段 2 改直接 import）


class GuidedError(ValueError):
    """事件不合法（必填未完成、步驟停止、沒帶確認…）；API 回 400。"""


# ---------------------------------------------------------------- 步驟定義
@dataclass(frozen=True)
class StepDef:
    id: str
    no: int
    title: str
    tools: tuple[str, ...]      # 進到這一步之前 AI 先跑的既有工具
    basis: tuple[str, ...]      # 依據（知識庫文件）


STEPS: tuple[StepDef, ...] = (
    StepDef("docs", 1, "文件齊備", ("get_credit_case", "get_borrower_profile", "check_documents"), ("KB-CR-03",)),
    StepDef("external", 2, "外部查核", ("get_external_checks",), ("KB-CR-02", "KB-CR-05")),
    StepDef("findings", 3, "疑點確認", ("analyze_financials", "analyze_bank_relationship", "cross_validate"), ("KB-CR-02",)),
    StepDef("terms", 4, "額度與條件", ("estimate_credit_need", "evaluate_collateral", "score_credit", "propose_terms"),
            ("KB-CR-06", "KB-CR-07", "KB-CR-08")),
    StepDef("review", 5, "審查員提問", ("propose_terms", "search_bank_docs", "write_section", "check_credit_compliance",
                                     "request_ai_review"), ("KB-CR-01", "KB-CR-04")),
    StepDef("submit", 6, "報告確認與送審", ("write_section", "check_credit_compliance"), ("KB-CR-01",)),
)
STEP_IDS = tuple(s.id for s in STEPS)
BY_ID = {s.id: s for s in STEPS}

# 進度軸：工具 → (名稱, 正在做什麼)。待對齊 S0 的 guided/labels.py
LABELS = {
    "get_credit_case": ("讀取案件", "讀取申請內容"),
    "get_borrower_profile": ("借戶概況", "讀取借戶、負責人與關係人"),
    "check_documents": ("文件齊備", "比對應備文件清單"),
    "get_external_checks": ("外部查核", "查詢模擬聯徵、訴訟與裁罰"),
    "analyze_financials": ("財務分析", "計算三年財務比率"),
    "analyze_bank_relationship": ("往來實績", "彙整本行入帳與餘額"),
    "cross_validate": ("三流交叉驗證", "比對 401、財報、本行入帳"),
    "estimate_credit_need": ("額度試算", "依營運週期試算週轉金"),
    "evaluate_collateral": ("擔保與信保", "評估擔保品與信保成數"),
    "score_credit": ("5P 與評等", "計算 5P 分數與內部評等"),
    "propose_terms": ("條件建議", "產生額度、期限與承諾條件"),
    "search_bank_docs": ("查詢規定", "查詢授信內規"),
    "write_section": ("撰寫報告", "撰寫報告段落"),
    "check_credit_compliance": ("合規檢查", "檢查授信規則 R-C01～R-C15"),
    "request_ai_review": ("AI 審查員", "獨立審查報告並提出問題"),
    "update_credit_case": ("更新案件條件", "改為擔保授信"),
}
FIRST_WRITE = ("c1_summary", "c2_borrower", "c3_business", "c4_financials", "c5_relationship", "c6_findings",
               "c7_need", "c8_repayment", "c10_score", "c11_risks", "c12_terms")
AFTER_REVIEW_WRITE = ("c6_findings", "c11_risks", "c12_terms")


# ---------------------------------------------------------------- 小工具
def _wan(x: Any) -> str:
    v = (x or 0) / 10_000
    return f"{v:,.0f} 萬元" if abs(v) >= 100 or float(v).is_integer() else f"{v:,.1f} 萬元"


def _pct(x: Any) -> str:
    return "—" if x is None else f"{abs(x) * 100:.0f}%"


def _now_hm() -> str:
    return time.strftime("%H:%M")


def _fill(template: str, **kw: Any) -> str:
    return template.format(**kw)


# ---------------------------------------------------------------- 執行中的案件
@dataclass
class StepRun:
    status: str = "locked"
    summary: str = ""
    stop_code: str = ""
    stop_reason: str = ""
    ran: bool = False          # AI 已經為這一步跑過
    completed: bool = False    # 曾經完成過
    ai_did: list[str] = field(default_factory=list)
    extra_basis: list[dict] = field(default_factory=list)


@dataclass
class CreditRun:
    case_id: str
    session: Any
    steps: dict[str, StepRun] = field(default_factory=lambda: {s: StepRun() for s in STEP_IDS})
    values: dict[str, Any] = field(default_factory=dict)   # amount、commitments、finding_answers、notice…
    chat: list[dict] = field(default_factory=list)
    progress: list[dict] = field(default_factory=list)
    focus: dict | None = None
    closed: str = ""          # "returned"＝退回申請
    lock: threading.Lock = field(default_factory=threading.Lock)
    seq: int = 0

    @property
    def report(self):
        return self.session.proposal

    def current(self) -> str | None:
        return next((s for s in STEP_IDS if self.steps[s].status in ("current", "stopped")), None)


_RUNS: dict[str, CreditRun] = {}
_RUNS_LOCK = threading.Lock()


def _sessions():
    from ..main import sessions
    return sessions


def reset() -> None:
    """重置 Demo：清掉所有引導進度（已送審的報告在 session 裡，跟著 /api/reset 清掉）。"""
    with _RUNS_LOCK:
        _RUNS.clear()


def _ctx(run: CreditRun):
    from ..tools.registry import ToolContext
    return ToolContext(store=None, customer_id=run.case_id, session=run.session)


def _call(run: CreditRun, name: str, args: dict | None = None) -> dict:
    from ..tools.registry import load_tools
    result = load_tools()[name].handler(dict(args or {}), _ctx(run))
    return {k: v for k, v in result.items() if k != "_events"}


def _result(run: CreditRun, tool: str) -> dict:
    r = run.report
    return (r.results.get(tool) if r is not None else None) or {}


def _new_run(case_id: str, actor: Any = None) -> CreditRun:
    from .store import CreditError
    try:
        cw.credit_store().case(case_id)
    except (CreditError, KeyError) as exc:
        raise GuidedError(f"沒有這個案件：{case_id}") from exc
    session = _sessions().create(case_id, WORKFLOW_ID)
    session.actor = actor
    run = CreditRun(case_id=case_id, session=session)
    for _ in _enter(run, "docs", first=True):
        pass
    return run


def _get_run(case_id: str, actor: Any = None) -> CreditRun:
    with _RUNS_LOCK:
        run = _RUNS.get(case_id)
        if run is None or _sessions().get(run.session.session_id) is None:   # 沒開始過，或 /api/reset 清掉了 session
            run = _new_run(case_id, actor)
            _RUNS[case_id] = run
    if actor is not None:
        run.session.actor = actor
    return run


# ---------------------------------------------------------------- 對話
def _option(label: str, event: str, value: Any) -> dict:
    return {"label": label, "event": event, "value": copy.deepcopy(value)}


def _say(run: CreditRun, text: str, options: list[tuple], step_id: str | None) -> None:
    run.seq += 1
    run.chat.append({"id": f"m{run.seq}", "who": "agent", "text": text,
                     "options": [_option(*o) for o in options], "step_id": step_id})


def _staff(run: CreditRun, text: str, step_id: str | None) -> None:
    run.seq += 1
    run.chat.append({"id": f"m{run.seq}", "who": "staff", "text": text, "options": [], "step_id": step_id})


# ---------------------------------------------------------------- 「AI 做了什麼」一行一句
def _did(run: CreditRun, tool: str, res: dict) -> str | None:
    if tool == "get_credit_case":
        case = res.get("case") or {}
        return (f"讀取案件：{case.get('purpose_text', '')}，申請 {_wan(case.get('requested_amount'))}，"
                f"{case.get('tenor_months')} 個月")
    if tool == "get_borrower_profile":
        return f"借戶概況：{res.get('industry_label', '')}，員工 {res.get('employees')} 人" + \
            ("；屬本行利害關係人" if res.get("is_interested_party") else "")
    if tool == "check_documents":
        miss = res.get("missing") or []
        got = len(res.get("required") or []) - len(miss)
        return f"文件齊備：應備 {len(res.get('required') or [])} 份，已收 {got} 份" + (f"，缺 {len(miss)} 份" if miss else "")
    if tool == "get_external_checks":
        w = res.get("warnings") or []
        return "外部查核：" + ("拒絕往來戶" if res.get("stop") else (f"{len(w)} 項提醒" if w else "無退票、訴訟與裁罰紀錄"))
    if tool == "analyze_financials":
        y = (res.get("years") or [{}])[-1]
        return f"財務分析：{y.get('year')} 年流動比率 {y.get('current_ratio')}、負債比 {_pct(y.get('debt_ratio'))}"
    if tool == "analyze_bank_relationship":
        return f"往來實績：2025 年本行入帳 {_wan(res.get('inflow_2025'))}"
    if tool == "cross_validate":
        return f"三流交叉驗證：high {res.get('high_count', 0)} 項、medium {res.get('medium_count', 0)} 項"
    if tool == "estimate_credit_need":
        return f"額度試算：營運週轉金需求 {_wan(res.get('wc_need'))}，建議上限 {_wan(res.get('wc_cap'))}"
    if tool == "evaluate_collateral":
        if res.get("secured"):
            return f"擔保與信保：擔保品放款值 {_wan(res.get('collateral_loan_value'))}"
        if res.get("sme_guarantee_requested"):
            return f"擔保與信保：信保 {_pct(res.get('guarantee_ratio'))}，保證金額 {_wan(res.get('guaranteed_amount'))}"
        return "擔保與信保：無擔保品、未申請信保"
    if tool == "score_credit":
        return f"5P 評等：總分 {res.get('total')}，內部評等 {res.get('rating')}"
    if tool == "propose_terms":
        return f"條件建議：額度 {_wan(res.get('amount'))}，{len(res.get('conditions') or [])} 項條件，{res.get('approval_level', '')}"
    if tool == "search_bank_docs":
        return f"查詢規定：找到 {len(res.get('passages') or [])} 段相關內規"
    if tool == "check_credit_compliance":
        return f"合規檢查第 {res.get('round')} 輪：BLOCK {res.get('block_count', 0)} 項、WARN {res.get('warn_count', 0)} 項"
    if tool == "request_ai_review":
        return f"AI 審查員：提出 {len(res.get('questions') or [])} 題，high {res.get('high_count', 0)} 題"
    if tool == "update_credit_case":
        return "更新案件條件：改為十足擔保（定存質押）"
    return None


# ---------------------------------------------------------------- 進度軸＋呼叫工具
def _progress(run: CreditRun, tool: str, status: str, activity: str | None = None) -> dict:
    label, doing = LABELS.get(tool, ("處理中", "處理中"))
    item = next((p for p in run.progress if p["stage"] == tool), None)
    if item is None:
        item = {"stage": tool, "label": label, "status": status, "activity": activity or doing,
                "eta_seconds": 2, "done_at": None}
        run.progress.append(item)
    item["status"] = status
    item["activity"] = activity or item["activity"]
    if status == "done":
        item["done_at"], item["eta_seconds"] = _now_hm(), 0
    return {"type": "progress", "item": dict(item)}


def _run_tool(run: CreditRun, step_id: str, tool: str, args: dict | None = None,
              activity: str | None = None, did: bool = True) -> Iterator[dict]:
    yield _progress(run, tool, "running", activity)
    res = _call(run, tool, args)
    yield _progress(run, tool, "done", activity)
    line = _did(run, tool, res) if did else None
    if line:
        run.steps[step_id].ai_did.append(line)
    run.values.setdefault("_last", {})[tool] = res


# ---------------------------------------------------------------- 段落文字（沿用 mock_credit 的模板）
def _section_text(run: CreditRun, sid: str, warns: list[str] | None = None, extra: str = "") -> tuple[str, list[str]]:
    from ..llm.providers.mock_credit import CreditScript

    class _Texts(CreditScript):
        def __init__(self, results: dict):   # noqa: D401 — 不讀對話，直接讀報告裡的工具結果
            self._results = results

        def last(self, name: str) -> dict:
            return self._results.get(name) or {}

        def citation(self, prefer: str = "") -> str:
            return ""

    r = run.report
    results = dict(r.results)
    results["get_credit_case"] = results.get("get_credit_case") or {"case": r.effective_case()}
    results["get_credit_case"] = {**results["get_credit_case"], "case": r.effective_case()}
    results["check_credit_compliance"] = r.latest_check or {}
    return _Texts(results).section_text(sid, warns or [], extra)


def _write(run: CreditRun, step_id: str, sids: tuple[str, ...], warns: list[str] | None = None,
           extra: dict[str, str] | None = None) -> Iterator[dict]:
    n = len(sids)
    for i, sid in enumerate(sids, 1):
        text, addresses = _section_text(run, sid, warns if sid == "c13_compliance" else None, (extra or {}).get(sid, ""))
        yield _progress(run, "write_section", "running", f"第 {i}／{n} 段")
        res = _call(run, "write_section", {"section_id": sid, "text": text, "addresses": addresses})
        if res.get("status") == "rejected":   # 段落檢查退回：改寫保守版，不重試
            _call(run, "write_section", {"section_id": sid, "text": "本段數字見上方表格，文字說明待 RM 補充。",
                                         "addresses": addresses})
    yield _progress(run, "write_section", "done", f"已完成 {n} 段")
    run.steps[step_id].ai_did.append(f"撰寫報告：完成 {n} 段")


def _check(run: CreditRun, step_id: str) -> Iterator[dict]:
    """合規檢查；有未說明的 WARN 就寫第 13 段再檢查一次（同既有劇本）。回傳最新結果放在 values["_check"]。"""
    yield from _run_tool(run, step_id, "check_credit_compliance")
    r = run.report
    if not r.latest_check.get("block_count") and r.unaddressed_warns():
        yield from _write(run, step_id, ("c13_compliance",), warns=r.unaddressed_warns())
        yield from _run_tool(run, step_id, "check_credit_compliance")


# ---------------------------------------------------------------- 每一步 AI 先跑的事＋停止判斷
def _ai_docs(run: CreditRun) -> Iterator[dict]:
    for t in BY_ID["docs"].tools:
        yield from _run_tool(run, "docs", t)


def _ai_external(run: CreditRun) -> Iterator[dict]:
    yield from _run_tool(run, "external", "get_external_checks")


def _ai_findings(run: CreditRun) -> Iterator[dict]:
    for t in BY_ID["findings"].tools:
        yield from _run_tool(run, "findings", t)


def _suggested_amount(case: dict, need: dict, policy: dict) -> int:
    """AI 預選額度：申請額度超過週轉金上限 1.5 倍（R-C08 BLOCK）時，改成上限的 1.1 倍取整到 10 萬（同既有劇本）。"""
    requested = int(case.get("requested_amount") or 0)
    cap = need.get("wc_cap") or 0
    if cap > 0 and requested > cap * 1.5:
        amount = int(math.floor(cap * 1.1 / 100_000) * 100_000)
        if amount > 0:
            return amount
    return requested


def _ai_terms(run: CreditRun) -> Iterator[dict]:
    for t in ("estimate_credit_need", "evaluate_collateral", "score_credit"):
        yield from _run_tool(run, "terms", t)
    r = run.report
    if "amount" not in run.values or run.values.get("_amount_by") != "rm":
        run.values["amount"] = _suggested_amount(r.effective_case(), _result(run, "estimate_credit_need"),
                                                 cw.credit_store().policy)
        run.values["_amount_by"] = "ai"
    if "commitments" not in run.values:
        ids = {f["finding_id"] for f in _result(run, "cross_validate").get("findings", [])}
        run.values["commitments"] = list(M.COMMITMENTS[:2]) if ids & set(M.COMMIT_TRIGGERS) else []
    yield from _run_tool(run, "terms", "propose_terms",
                         {"amount": run.values["amount"], "conditions": run.values["commitments"]})


def _ai_review(run: CreditRun) -> Iterator[dict]:
    yield from _run_tool(run, "review", "propose_terms",
                         {"amount": run.values.get("amount"), "conditions": run.values.get("commitments", [])}, did=False)
    try:
        yield _progress(run, "search_bank_docs", "running")
        res = _call(run, "search_bank_docs", {"query": "授信 核決權限 利害關係人 週轉金", "category": "credit"})
        yield _progress(run, "search_bank_docs", "done")
        line = _did(run, "search_bank_docs", res)
        if line:
            run.steps["review"].ai_did.append(line)
        run.steps["review"].extra_basis = [{"id": p.get("id") or p.get("passage_id"), "title": p.get("title", "")}
                                           for p in (res.get("passages") or [])[:3] if p.get("id") or p.get("passage_id")]
    except Exception:  # 查規定失敗不影響主線（demo 穩定優先）
        yield _progress(run, "search_bank_docs", "done", "略過")
    yield from _write(run, "review", FIRST_WRITE)
    yield from _check(run, "review")
    if not run.report.latest_check.get("block_count"):
        yield from _run_tool(run, "review", "request_ai_review")


def _ai_submit(run: CreditRun) -> Iterator[dict]:
    answers = [q.get("answer") for q in run.report.review_questions if q.get("answer")]
    extra = {"c6_findings": "RM 查證回覆：" + "；".join(a.strip() for a in answers[:2])} if answers else {}
    yield from _write(run, "submit", AFTER_REVIEW_WRITE, extra=extra)
    yield from _check(run, "submit")


AI_RUN: dict[str, Callable[[CreditRun], Iterator[dict]]] = {
    "docs": _ai_docs, "external": _ai_external, "findings": _ai_findings,
    "terms": _ai_terms, "review": _ai_review, "submit": _ai_submit,
}


def _stop_check(run: CreditRun, step_id: str) -> tuple[str, dict]:
    """回 (停止代號, 句型參數)；不用停回 ("", {})。"""
    r = run.report
    if step_id == "docs":
        doc = _result(run, "check_documents")
        miss = doc.get("missing") or []
        if miss:
            return "docs_missing", {"n": len(miss), "codes": "、".join(m["code"] for m in miss),
                                    "names": "、".join(f"{m['code']} {m['name']}" for m in miss)}
    if step_id == "external":
        if _result(run, "get_external_checks").get("stop"):
            return "rejected_account", {}
        if _result(run, "get_borrower_profile").get("is_interested_party") and not r.effective_case().get("secured"):
            return "interested_unsecured", {}
    if step_id in ("review", "submit"):
        check = r.latest_check or {}
        if check.get("block_count"):
            return "compliance_block", {"rules": "、".join(check.get("blocks", []))}
    return "", {}


# ---------------------------------------------------------------- 必填與摘要
def _missing_required(run: CreditRun, step_id: str) -> list[str]:
    r = run.report
    if step_id == "findings":
        answers = run.values.get("finding_answers", {})
        return [f["finding_id"] for f in _findings(run) if not str(answers.get(f["finding_id"], "")).strip()]
    if step_id == "terms":
        return [] if int(run.values.get("amount") or 0) > 0 else ["amount"]
    if step_id == "review":
        return r.unanswered_high() if r is not None else []
    if step_id == "submit":
        return r.submit_problems() if r is not None else ["report"]
    return []


def _findings(run: CreditRun) -> list[dict]:
    return [f for f in _result(run, "cross_validate").get("findings", []) if f.get("severity") in ("high", "medium")]


def _terms_line(run: CreditRun) -> tuple[str, str, int]:
    t = _result(run, "propose_terms")
    months = int(t.get("tenor_months") or 12)
    tenor = f"{months // 12} 年" if months % 12 == 0 else f"{months} 個月"
    amount = _wan(run.values.get("amount") or t.get("amount"))
    return amount.replace(" 萬元", " 萬"), tenor, len(run.values.get("commitments", []))


def _external_result(run: CreditRun) -> str:
    n = len(_result(run, "get_external_checks").get("warnings") or [])
    return f"{n} 項提醒" if n else "無異常"


def _summary(run: CreditRun, step_id: str) -> str:
    r = run.report
    if step_id == "docs":
        d = _result(run, "check_documents")
        req = len(d.get("required") or [])
        return _fill(M.SUMMARIES["docs"], received=req - len(d.get("missing") or []), required=req)
    if step_id == "external":
        if r.case_override.get("secured"):
            return "改為十足擔保（定存質押）"
        return _fill(M.SUMMARIES["external"], result=_external_result(run))
    if step_id == "findings":
        n = len(_findings(run))
        return _fill(M.SUMMARIES["findings"], n=n) if n else M.SUMMARIES["findings_none"]
    if step_id == "terms":
        amount, tenor, n = _terms_line(run)
        return _fill(M.SUMMARIES["terms"], amount=amount, tenor=tenor, n=n)
    if step_id == "review":
        return _fill(M.SUMMARIES["review"], n=sum(1 for q in r.review_questions if q.get("answer")))
    return M.SUMMARIES["submit"]


def _question(run: CreditRun, step_id: str) -> tuple[str, list[tuple]]:
    """進到這一步時 Agent 的提問與選項。"""
    if step_id == "docs":
        return M.QUESTIONS["docs"], M.OPTIONS["docs"]
    if step_id == "external":
        return _fill(M.QUESTIONS["external"], result=_external_result(run)), M.OPTIONS["external"]
    if step_id == "findings":
        fs = _findings(run)
        if not fs:
            return M.QUESTIONS["findings_none"], M.OPTIONS["findings_none"]
        q = _finding_question(fs[0])
        return q["question"], [(o, "answer", {"question_id": q["id"], "answer": o}) for o in q["options"][:4]]
    if step_id == "terms":
        amount, _, n = _terms_line(run)
        return _fill(M.QUESTIONS["terms"], amount=amount, n=n), M.OPTIONS["terms"]
    if step_id == "review":
        qs = run.report.review_questions
        high = sum(1 for q in qs if q["severity"] == "high")
        first = _review_items(run)[:1]
        opts = [(o, "answer", {"question_id": first[0]["id"], "answer": o}) for o in first[0]["options"]] if first else []
        if len(opts) < 2:
            opts = [("逐題回覆", "goto", "review"), ("查看報告", "goto", "review")]
        return _fill(M.QUESTIONS["review"], n=len(qs), high=high), opts
    return M.QUESTIONS["submit"], M.OPTIONS["submit"]


# ---------------------------------------------------------------- 進入一步（AI 先跑）
def _enter(run: CreditRun, step_id: str, first: bool = False, prev: str | None = None) -> Iterator[dict]:
    st = run.steps[step_id]
    if st.ran and st.status not in ("stale",) and not st.stop_code:
        st.status = "current"          # 跑過、沒變：直接打開，不重跑
        if not first:
            q, opts = _question(run, step_id)
            _say(run, _with_prefix(run, prev, q), opts, step_id)
        return
    run.progress = []
    st.ai_did = []
    yield from AI_RUN[step_id](run)
    st.ran = True
    code, kw = _stop_check(run, step_id)
    if code:
        st.status, st.stop_code, st.stop_reason = "stopped", code, _fill(M.STOP_REASONS[code], **kw)
        _say(run, _fill(M.STOP_MESSAGES[code], **kw), M.STOP_OPTIONS[code], step_id)
        return
    st.status, st.stop_code, st.stop_reason = "current", "", ""
    q, opts = _question(run, step_id)
    _say(run, q if first else _with_prefix(run, prev, q), opts, step_id)


def _with_prefix(run: CreditRun, prev: str | None, question: str) -> str:
    if not prev:
        return question
    text = _fill(M.DONE_PREFIX, title=BY_ID[prev].title, summary=run.steps[prev].summary) + question
    return text if len(text) <= 60 else question


def _mark_stale_after(run: CreditRun, step_id: str) -> None:
    for sid in STEP_IDS[STEP_IDS.index(step_id) + 1:]:
        st = run.steps[sid]
        if st.status == "done" or (st.ran and st.status == "locked"):
            st.status = "stale" if st.status == "done" else "locked"
            st.ran = st.ran and st.status != "locked" and False or (st.status == "stale")
        if st.status == "stale":
            st.ran = True   # stale：進去時會重跑（_enter 看 status）


def _editable(run: CreditRun) -> None:
    if run.closed:
        raise GuidedError("本案已退回申請，不能再修改；請按「重新開始」")
    r = run.report
    if r is not None and r.locked:
        raise GuidedError(f"授信報告已送審（{r.public()['status_label']}），不能再修改")


# ---------------------------------------------------------------- 事件
def _require_current(run: CreditRun) -> str:
    cur = run.current()
    if cur is None:
        raise GuidedError("目前沒有進行中的步驟")
    return cur


def _ev_next(run: CreditRun, value: Any) -> Iterator[dict]:
    _editable(run)
    cur = _require_current(run)
    st = run.steps[cur]
    if st.status == "stopped":
        raise GuidedError(f"這一步已停止：{st.stop_reason}")
    missing = _missing_required(run, cur)
    if missing:
        raise GuidedError("必填項目未完成：" + "、".join(missing))
    if cur == "submit":
        raise GuidedError("最後一步請按「送審」並確認")
    st.status, st.completed, st.summary = "done", True, _summary(run, cur)
    nxt = STEP_IDS[STEP_IDS.index(cur) + 1]
    yield from _enter(run, nxt, prev=cur)


def _goto(run: CreditRun, target: str) -> None:
    if target not in BY_ID:
        raise GuidedError(f"沒有這一步：{target}")
    tst = run.steps[target]
    cur = run.current()
    if cur == target:
        return
    if tst.status not in ("done", "stale") and not (tst.ran and tst.status == "locked"):
        raise GuidedError("這一步還沒開始，不能跳過去")
    if cur is not None and run.steps[cur].status == "current":
        run.steps[cur].status = "done" if run.steps[cur].completed else "locked"
    if tst.status == "stale":
        raise GuidedError("這一步需重新確認：請從前一步按「下一步」")
    tst.status = "current"


def _ev_goto(run: CreditRun, value: Any) -> Iterator[dict]:
    target = value.get("step_id") if isinstance(value, dict) else value
    if run.closed or (run.report is not None and run.report.locked):
        # 已送審或退回：只能看，不改狀態
        run.focus = {"step_id": target, "component_id": None, "field": None}
        return
        yield  # pragma: no cover
    _goto(run, str(target))
    return
    yield  # pragma: no cover


def _ev_back(run: CreditRun, value: Any) -> Iterator[dict]:
    cur = _require_current(run)
    i = STEP_IDS.index(cur)
    if i == 0:
        raise GuidedError("已經是第一步")
    prev = STEP_IDS[i - 1]
    if run.steps[cur].status == "stopped":
        raise GuidedError("這一步已停止，請用停止原因旁的按鈕處理")
    run.steps[cur].status = "done" if run.steps[cur].completed else "locked"
    run.steps[prev].status = "current"
    return
    yield  # pragma: no cover


def _ev_field(run: CreditRun, value: Any) -> Iterator[dict]:
    """改值（不呼叫模型、不新增對話）。value＝{field, value}。"""
    _editable(run)
    cur = _require_current(run)
    if not isinstance(value, dict) or "field" not in value:
        raise GuidedError("field 事件要帶 {field, value}")
    name, v = value["field"], value.get("value")
    if name == "action" and v == "notice":
        _make_notice(run)
        return
    if run.steps[cur].status == "stopped":
        raise GuidedError(f"這一步已停止：{run.steps[cur].stop_reason}")
    if name == "amount" and cur == "terms":
        try:
            amount = int(v)
        except (TypeError, ValueError) as exc:
            raise GuidedError("額度要是整數（元）") from exc
        if amount <= 0:
            raise GuidedError("額度要大於 0")
        run.values["amount"], run.values["_amount_by"] = amount, "rm"
    elif name == "commitments" and cur == "terms":
        if not isinstance(v, list) or any(c not in M.COMMITMENTS for c in v):
            raise GuidedError("承諾條件只能從清單選")
        run.values["commitments"] = [c for c in M.COMMITMENTS if c in v]
    else:
        raise GuidedError(f"這一步沒有欄位 {name}")
    _mark_stale_after(run, cur)
    return
    yield  # pragma: no cover


def _ev_answer(run: CreditRun, value: Any) -> Iterator[dict]:
    """回覆疑點（步驟 3）或審查員提問（步驟 5）；不呼叫模型、不新增 Agent 訊息。"""
    _editable(run)
    cur = _require_current(run)
    if not isinstance(value, dict) or not str(value.get("answer", "")).strip():
        raise GuidedError("回覆不能是空的")
    qid, answer = str(value.get("question_id")), str(value["answer"]).strip()
    if answer == M.SELF_FILL:
        raise GuidedError("請在欄位內填寫回覆內容")
    if cur == "findings":
        if qid not in {f["finding_id"] for f in _findings(run)}:
            raise GuidedError(f"沒有這個疑點：{qid}")
        run.values.setdefault("finding_answers", {})[qid] = answer
    elif cur == "review":
        _answer_review(run, qid, answer)
    else:
        raise GuidedError("這一步沒有要回覆的問題")
    _mark_stale_after(run, cur)
    return
    yield  # pragma: no cover


def _answer_review(run: CreditRun, qid: str, answer: str) -> None:
    """跟 POST /api/credit/reports/{id}/review/{qid}/answer 同一套：寫回覆、稽核、重跑合規（R-C12）。"""
    from ..api_credit import _recheck
    from ..auth.deps import actor_of
    from ..wealth import audit
    r = run.report
    q = next((x for x in r.review_questions if x["question_id"] == qid), None)
    if q is None:
        raise GuidedError(f"沒有這一題：{qid}")
    name, uid = actor_of(getattr(run.session, "actor", None), r.rm_name)
    q["answer"], q["answered_at"], q["answered_by"] = answer, audit.now_text(), name
    audit.append(name, "answer_review", r.report_id, {"question_id": qid, "severity": q["severity"]}, actor_id=uid)
    _recheck(run.session, "RM 回覆審查員")
    r.refresh_generated()


def _ev_accept(run: CreditRun, value: Any) -> Iterator[dict]:
    _editable(run)
    cur = _require_current(run)
    st = run.steps[cur]
    if st.status == "stopped" and st.stop_code == "interested_unsecured" and (value or {}).get("choice") == "secured":
        cols = _result(run, "get_credit_case").get("available_collaterals") or []
        td = [c["collateral_id"] for c in cols if c.get("type") == "定存單"] or [c["collateral_id"] for c in cols[:1]]
        if not td:
            raise GuidedError("這個借戶沒有可用的擔保品")
        run.progress = []
        yield from _run_tool(run, cur, "update_credit_case",
                             {"secured": True, "collateral_ids": td, "reason": "RM 選擇改為十足擔保（定存質押）"})
        code, kw = _stop_check(run, cur)
        if code:
            st.stop_code, st.stop_reason = code, _fill(M.STOP_REASONS[code], **kw)
            _say(run, _fill(M.STOP_MESSAGES[code], **kw), M.STOP_OPTIONS[code], cur)
            return
        st.status, st.stop_code, st.stop_reason = "current", "", ""
        _mark_stale_after(run, cur)
        _say(run, M.AFTER_SECURED, M.OPTIONS["external"], cur)
        return
    yield from _ev_next(run, value)


def _ev_reject(run: CreditRun, value: Any) -> Iterator[dict]:
    _editable(run)
    cur = _require_current(run)
    run.closed = "returned"
    st = run.steps[cur]
    st.status = "stopped"
    st.stop_code, st.stop_reason = "returned", M.STOP_REASONS["returned"]
    _say(run, M.QUESTIONS["returned"], M.OPTIONS["returned"], cur)
    return
    yield  # pragma: no cover


def _ev_submit(run: CreditRun, value: Any) -> Iterator[dict]:
    _editable(run)
    cur = _require_current(run)
    if cur != "submit" or run.steps[cur].status != "current":
        raise GuidedError("還沒到送審這一步")
    if not (isinstance(value, dict) and value.get("confirm") is True):
        raise GuidedError("送審要先在確認卡按「確認」")
    problems = run.report.submit_problems()
    if problems:
        raise GuidedError("不能送審：" + "；".join(problems))
    run.progress = []
    _call(run, "submit_credit_case", {"note": str((value or {}).get("note", ""))})
    st = run.steps[cur]
    st.status, st.completed, st.summary = "done", True, _summary(run, cur)
    _say(run, M.QUESTIONS["submitted"], M.OPTIONS["submitted"], cur)
    return
    yield  # pragma: no cover


def _ev_select(run: CreditRun, value: Any) -> Iterator[dict]:
    """選擇（承諾條件勾選、停止時的「產生補件通知」）；同 field，不呼叫模型。"""
    if isinstance(value, dict) and value.get("field") == "action" and value.get("value") == "notice":
        _make_notice(run)
        return
    yield from _ev_field(run, value)


def _make_notice(run: CreditRun) -> None:
    doc = _result(run, "check_documents")
    miss = doc.get("missing") or []
    if not miss:
        raise GuidedError("文件已齊全，不需要補件通知")
    case = run.report.effective_case()
    run.values["notice"] = _fill(M.NOTICE, borrower=run.report.borrower_name, purpose=case.get("purpose_text", ""),
                                 items="、".join(m["name"] for m in miss))


HANDLERS: dict[str, Callable[[CreditRun, Any], Iterator[dict]]] = {
    "next": _ev_next, "back": _ev_back, "goto": _ev_goto, "field": _ev_field, "select": _ev_select,
    "answer": _ev_answer, "accept": _ev_accept, "reject": _ev_reject, "submit": _ev_submit,
}


# ---------------------------------------------------------------- 工作頁元件
def _finding_question(f: dict) -> dict:
    a, b = f.get("a") or {}, f.get("b") or {}
    year = str(f.get("period", ""))[:4]
    kw = {"year": year, "diff_pct": _pct(f.get("diff_pct")), "a_pct": _pct(a.get("value")), "b_pct": _pct(b.get("value")),
          "b_dir": "減少" if (b.get("value") or 0) < 0 else "增加", "a_val": a.get("value"), "b_val": b.get("value")}
    tpl = M.FINDING_QUESTIONS.get(f["finding_id"], "{title}有差異，原因？")
    return {"id": f["finding_id"], "severity": f.get("severity"), "question": tpl.format(title=f.get("title", ""), **kw),
            "options": list(M.FINDING_OPTIONS.get(f["finding_id"], M.DEFAULT_FINDING_OPTIONS)),
            "allow_free_text": True, "allow_upload": True,
            "evidence": [{"label": a.get("label"), "value": a.get("value"), "source": f"cross_validate.{f['finding_id']}.a"},
                         {"label": b.get("label"), "value": b.get("value"), "source": f"cross_validate.{f['finding_id']}.b"}]}


def _review_items(run: CreditRun) -> list[dict]:
    qs = sorted(run.report.review_questions, key=lambda q: {"high": 0, "medium": 1, "low": 2}.get(q["severity"], 3))
    out = []
    for q in qs:
        key = q.get("finding_id") or q.get("section_id")
        out.append({"id": q["question_id"], "severity": q["severity"], "question": q["question"],
                    "options": list(M.REVIEW_OPTIONS.get(key, M.DEFAULT_REVIEW_OPTIONS)),
                    "answer": q.get("answer"), "allow_free_text": True, "section_id": q.get("section_id"),
                    "evidence": q.get("evidence", [])})
    return out


def _components(run: CreditRun, step_id: str) -> list[dict]:
    r = run.report
    if r is None or not run.steps[step_id].ran:
        return []
    if step_id == "docs":
        d = _result(run, "check_documents")
        missing = {m["code"] for m in d.get("missing") or []}
        items = [{"code": x["code"], "label": f"{x['code']} {x['name']}", "status": "缺" if x["code"] in missing else "已收",
                  "note": x.get("reason", "")} for x in d.get("required") or []]
        comps = [{"id": "documents", "type": "checklist", "title": "應備文件", "items": items}]
        if run.values.get("notice"):
            comps.append({"id": "notice", "type": "notice", "title": "補件通知（客戶在官網看得到）", "text": run.values["notice"]})
        return comps
    if step_id == "external":
        ext = _result(run, "get_external_checks")
        jcic = ext.get("jcic") or {}
        rp = jcic.get("responsible_person") or {}
        ip = _result(run, "get_borrower_profile").get("is_interested_party")
        secured = r.effective_case().get("secured")
        lights = [
            {"id": "jcic", "label": "聯徵", "level": "red" if jcic.get("rejected_account") else
             ("yellow" if jcic.get("overdue_12m") or rp.get("overdue_12m") else "green"),
             "text": "拒絕往來戶" if jcic.get("rejected_account") else
             f"企業逾期 {jcic.get('overdue_12m', 0)} 次、負責人逾期 {rp.get('overdue_12m', 0)} 次"},
            {"id": "bounced", "label": "退票", "level": "yellow" if jcic.get("bounced_checks_12m") else "green",
             "text": f"近 12 個月 {jcic.get('bounced_checks_12m', 0)} 張"},
            {"id": "lawsuits", "label": "訴訟", "level": "yellow" if ext.get("lawsuits") else "green",
             "text": f"{len(ext.get('lawsuits') or [])} 件"},
            {"id": "penalties", "label": "裁罰", "level": "yellow" if ext.get("penalties") else "green",
             "text": f"{len(ext.get('penalties') or [])} 件"},
            {"id": "interested", "label": "利害關係人", "level": ("yellow" if secured else "red") if ip else "green",
             "text": ("是；已改為十足擔保" if secured else "是；不得無擔保授信") if ip else "否"},
        ]
        return [{"id": "external", "type": "lights", "title": "外部查核（模擬資料）", "items": lights,
                 "notes": ext.get("warnings") or []}]
    if step_id == "findings":
        answers = run.values.get("finding_answers", {})
        items = [{**_finding_question(f), "answer": answers.get(f["finding_id"])} for f in _findings(run)]
        return [{"id": "findings", "type": "qa", "title": "疑點確認", "items": items,
                 "required": [i["id"] for i in items]}]
    if step_id == "terms":
        need, t = _result(run, "estimate_credit_need"), _result(run, "propose_terms")
        requested = int(r.effective_case().get("requested_amount") or 0)
        cap = int(need.get("wc_cap") or 0)
        base = [c for c in t.get("conditions", []) if c not in M.COMMITMENTS]
        return [
            {"id": "amount", "type": "slider", "title": "建議額度", "field": "amount", "unit": "元",
             "min": 100_000, "max": max(requested, int(cap * 1.5)), "step": 100_000,
             "value": int(run.values.get("amount") or 0), "reference": cap, "reference_label": "試算參考額度",
             "source": "estimate_credit_need.wc_cap"},
            {"id": "calc", "type": "calc_card", "title": "額度試算", "rows": [
                {"label": "合理週轉金需求", "value": need.get("wc_need"), "unit": "元", "source": "estimate_credit_need.wc_need"},
                {"label": "週轉金建議上限", "value": cap, "unit": "元", "source": "estimate_credit_need.wc_cap"},
                {"label": "營授比", "value": need.get("loan_to_revenue"), "unit": "%", "source": "estimate_credit_need.loan_to_revenue"},
                {"label": "DSCR", "value": need.get("dscr"), "unit": "倍", "source": "estimate_credit_need.dscr",
                 "note": None if need.get("dscr") else "短期週轉金，以營運週期內收現還款"},
                {"label": "內部評等", "value": _result(run, "score_credit").get("rating"), "unit": "", "source": "score_credit.rating"},
                {"label": "核決層級", "value": t.get("approval_level"), "unit": "", "source": "propose_terms.approval_level"},
            ]},
            {"id": "commitments", "type": "choice", "title": "承諾條件（AI 預選）", "field": "commitments", "multiple": True,
             "options": list(M.COMMITMENTS), "value": list(run.values.get("commitments", [])), "fixed": base},
        ]
    if step_id == "review":
        items = _review_items(run)
        return [{"id": "review", "type": "qa", "title": "AI 審查員提問", "items": items,
                 "required": [i["id"] for i in items if i["severity"] == "high"]}]
    if step_id == "submit":
        check = r.latest_check or {}
        return [
            {"id": "report", "type": "doc_preview", "title": "授信報告", "report_id": r.report_id,
             "status_label": r.public()["status_label"],
             "sections": [{"id": s.section_id if hasattr(s, "section_id") else sid, "title": s.title, "text": s.text}
                          for sid, s in r.sections.items()]},
            {"id": "compliance", "type": "lights", "title": "合規檢查", "items": [
                {"id": x["rule_id"], "label": f"{x['rule_id']} {x['title']}",
                 "level": "green" if x["status"] == "pass" else ("red" if x["severity"] == "BLOCK" else "yellow"),
                 "text": x["message"]} for x in check.get("results", [])]},
        ]
    return []


def _confirm(run: CreditRun) -> dict | None:
    if run.steps["submit"].status != "current" or run.report is None or run.report.submit_problems():
        return None
    from ..tools.registry import load_tools
    try:
        card = load_tools()["submit_credit_case"].describe_action({}, _ctx(run))
    except BankError:
        return None
    return {"event": "submit", "card": card}


def _basis(step: StepDef, st: StepRun) -> list[dict]:
    return [{"id": k, "title": M.KB_TITLES.get(k, k)} for k in step.basis] + list(st.extra_basis)


def state(run: CreditRun, role: str | None = None) -> dict:
    r = run.report
    steps = []
    for s in STEPS:
        st = run.steps[s.id]
        steps.append({"id": s.id, "no": s.no, "title": s.title, "status": st.status, "summary": st.summary,
                      "stop_reason": st.stop_reason or None,
                      "stop_actions": [_option(*o) for o in M.STOP_ACTIONS.get(st.stop_code, [])] if st.status == "stopped" else [],
                      "components": _components(run, s.id) if st.status != "locked" or st.ran else [],
                      "ai_did": list(st.ai_did), "basis": _basis(s, st),
                      "can_next": st.status == "current" and s.id != "submit" and not _missing_required(run, s.id)})
    review_actions = []
    if r is not None and r.status == "pending_review" and role in DECISION_ROLES:
        review_actions = [{"label": "核准", "decision": "approve"}, {"label": "附條件核准", "decision": "conditional"},
                          {"label": "退件", "decision": "return"}]
    return {"module": MODULE, "subject_id": run.case_id, "steps": steps, "progress": copy.deepcopy(run.progress),
            "chat": copy.deepcopy(run.chat), "focus": run.focus, "confirm": _confirm(run),
            "report_id": r.report_id if r is not None else None, "report_status": r.status if r is not None else None,
            "closed": run.closed or None, "review_actions": review_actions}


# ---------------------------------------------------------------- 對外（階段 2 的 API 照這幾個接）
def get_state(case_id: str, actor: Any = None, role: str | None = None) -> dict:
    run = _get_run(case_id, actor)
    return state(run, role)


def stream_event(case_id: str, event: str, value: Any = None, actor: Any = None, role: str | None = None,
                 delay: float = 0.0) -> Iterator[dict]:
    """事件 → NDJSON 串流：progress（AI 在跑時）…、state、done。delay 是 mock 每段停頓（demo 看得到在動）。"""
    if event not in EVENTS:
        raise GuidedError(f"不認得的事件：{event}")
    if event == "restart":
        with _RUNS_LOCK:
            _RUNS.pop(case_id, None)
        yield {"type": "state", "state": get_state(case_id, actor, role)}
        yield {"type": "done"}
        return
    run = _get_run(case_id, actor)
    if not run.lock.acquire(blocking=False):
        raise GuidedError("這個案件正在處理中，請稍後再試")
    try:
        run.focus = None
        for ev in HANDLERS[event](run, value):
            if delay and ev.get("item", {}).get("status") == "running":
                time.sleep(delay)
            yield ev
        yield {"type": "state", "state": state(run, role)}
        yield {"type": "done"}
    finally:
        run.lock.release()


def handle_event(case_id: str, event: str, value: Any = None, actor: Any = None, role: str | None = None) -> dict:
    """同 stream_event，但只回最後的狀態（測試與不需要串流的呼叫端用）。"""
    final = None
    for ev in stream_event(case_id, event, value, actor, role):
        if ev["type"] == "state":
            final = ev["state"]
    return final


def ask(case_id: str, text: str, actor: Any = None, role: str | None = None) -> dict:
    """行員打字發問：回答、不改步驟、不推進流程；問到某一步就高亮那一步（focus）。
    階段 1 用 mock 劇本的關鍵字回答；階段 2 接 S0 的共用引擎（經 LLM 閘道）。"""
    text = (text or "").strip()
    if not text:
        raise GuidedError("問題不能是空的")
    run = _get_run(case_id, actor)
    cur = run.current()
    _staff(run, text, cur)
    need = _result(run, "estimate_credit_need")
    reply, focus = M.ASK_FALLBACK, None
    for words, answer, step_id in M.ASK_RULES:
        if any(w in text for w in words):
            reply, focus = answer.format(wc_cap=_wan(need.get("wc_cap")) if need else "（尚未試算）"), step_id
            break
    _say(run, reply, [], cur)
    run.focus = {"step_id": focus, "component_id": None, "field": None} if focus else None
    return state(run, role)
