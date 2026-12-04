"""流程 A 工具的共用部分：授信資料、session 裡的授信報告、串流事件（跟 wealth/workbench.py 同一個做法）。

session 的 customer_id 在流程 A 是案號（CR-001…），工具從 ctx.customer_id 取案號。
"""
from __future__ import annotations

import copy
from typing import Any

from ..bank.store import BankError
from .report import CreditReport


def credit_store():
    from .store import get_credit_store
    return get_credit_store()


def case_id(ctx) -> str:
    return str(ctx.customer_id)


def case_info(ctx) -> tuple[Any, dict, dict]:
    """回 (store, 案件（套過 RM 的修改）, 借戶)。"""
    from .store import CreditError
    store = credit_store()
    try:
        case = dict(store.case(case_id(ctx)))
        borrower = store.borrower(case["customer_id"])
    except (CreditError, KeyError) as exc:
        raise BankError(str(exc)) from exc
    r = report(ctx, create=False)
    if r is not None:
        case.update(r.case_override)
    return store, case, borrower


def report(ctx, create: bool = True) -> CreditReport | None:
    session = ctx.session
    if session is None:
        return None
    if session.proposal is None and create:
        from .masking import mask_obj
        store = credit_store()
        case = store.case(case_id(ctx))
        borrower = mask_obj(store.borrower(case["customer_id"]))
        session.proposal = CreditReport.new(case, borrower, str(store.as_of), store.policy.get("ai_disclaimer"))
    p = session.proposal
    if p is not None and getattr(p, "kind", "") != "credit":
        raise BankError("這個 session 的文件不是授信報告")
    return p


def require_editable(r: CreditReport) -> None:
    if r.locked:
        raise BankError(f"授信報告已送審（{r.status}），已鎖定不能修改")


def updated_event(r: CreditReport, changed: list[str]) -> dict:
    r.refresh_generated()
    return {"type": "proposal_updated", "proposal_id": r.report_id, "changed": changed,
            "workflow_id": "credit_memo", "proposal": copy.deepcopy(r.public())}


def clean(result: dict) -> dict:
    return copy.deepcopy({k: v for k, v in result.items() if k != "_events"})


def record(ctx, tool: str, result: dict, section_data: dict | None = None, store_result: bool = True) -> dict:
    """把工具結果收進報告（數字追溯 R-C13、合規檢查、審查員都用），更新段落表格，附 proposal_updated 事件。"""
    r = report(ctx, create=True)
    if r is None:
        return result
    if store_result:
        r.results[tool] = clean(result)
    r.add_facts(tool, result)
    for sid, data in (section_data or {}).items():
        r.sections[sid].data = data
    result["_events"] = [updated_event(r, list(section_data or {}))]
    return result


def engine_results(store, case: dict, r: CreditReport | None) -> dict:
    """合規檢查、評等、條件建議需要的各項結果：報告裡有就用（Agent 呼叫過的），沒有就由程式直接算（純程式，不經模型）。"""
    from .collateral import evaluate_collateral
    from .crossval import cross_validate
    from .documents import check_documents
    from .external import get_external_checks
    from .financials import analyze_financials
    from .need import estimate_credit_need
    from .relationship import analyze_bank_relationship
    cid = case["case_id"]
    have = (r.results if r is not None else {})
    return {
        "documents": check_documents(store, cid, case_override=case),
        "external": have.get("get_external_checks") or get_external_checks(store, cid),
        "financials": have.get("analyze_financials") or analyze_financials(store, cid),
        "relationship": have.get("analyze_bank_relationship") or analyze_bank_relationship(store, cid),
        "crossval": cross_validate(store, cid),
        "need": estimate_credit_need(store, cid, case_override=case),
        "collateral": evaluate_collateral(store, cid, case_override=case),
    }
