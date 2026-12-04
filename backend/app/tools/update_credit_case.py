"""流程 A：記下 RM 在對話中改的案件條件（例如「客戶同意以定存質押」→ 改成擔保授信）。
只改這次 session 的報告（case_override），不動資料檔；只能在 RM 明確說了之後呼叫，Agent 不能自己決定改條件（README 13.7 CR-002）。"""
from __future__ import annotations

from ..bank.store import BankError
from ..credit import workbench as cw
from .registry import Tool, ToolContext

FIELDS = ("secured", "collateral_ids", "requested_amount", "tenor_months", "sme_guarantee_requested")


def handler(args: dict, ctx: ToolContext) -> dict:
    r = cw.report(ctx)
    if r is None:
        raise BankError("沒有授信報告")
    cw.require_editable(r)
    store, case, _ = cw.case_info(ctx)
    changes = {k: args[k] for k in FIELDS if k in args}
    if not changes:
        raise BankError("沒有要改的欄位")
    ids = changes.get("collateral_ids")
    if ids:
        known = {c["collateral_id"] for c in store.customer_collaterals(case["customer_id"])}
        bad = [i for i in ids if i not in known]
        if bad:
            raise BankError(f"不是這個借戶的擔保品：{'、'.join(bad)}")
    r.case_override.update(changes)
    r.edits_since_check = True
    result = {"status": "updated", "case_override": dict(r.case_override), "reason": args.get("reason", ""),
              "next": "條件改了：請重新跑 estimate_credit_need、evaluate_collateral、score_credit、propose_terms，再做合規檢查。"}
    return cw.record(ctx, "update_credit_case", result, store_result=False)


def summarize(r: dict) -> str:
    return "案件條件已更新：" + "、".join(f"{k}={v}" for k, v in r["case_override"].items())


TOOL = Tool(
    name="update_credit_case",
    description="RM 在對話中明確說要改案件條件時（例如「客戶同意以定存質押」），記下新的條件：secured（是否擔保）、collateral_ids（擔保品代號，要是這個借戶的）、requested_amount、tenor_months、sme_guarantee_requested；reason 寫 RM 的原話。只改本次報告，不改資料。RM 沒說就不能呼叫。",
    input_schema={"type": "object", "properties": {
        "secured": {"type": "boolean"}, "collateral_ids": {"type": "array", "items": {"type": "string"}},
        "requested_amount": {"type": "number"}, "tenor_months": {"type": "number"},
        "sme_guarantee_requested": {"type": "boolean"}, "reason": {"type": "string"},
    }, "required": ["reason"]},
    requires_confirmation=False, handler=handler, summarize=summarize,
)
