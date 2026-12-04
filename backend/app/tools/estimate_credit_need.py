"""流程 A：資金用途與額度試算（F-59，README 13.5.4）。依營運週期推算合理週轉金、扣掉現有短期借款與超額現金得出建議上限；營授比；中長期案件算 DSCR。"""
from __future__ import annotations

from ..credit import workbench as cw
from .registry import Tool, ToolContext


def handler(args: dict, ctx: ToolContext) -> dict:
    from ..credit.need import estimate_credit_need
    store, case, _ = cw.case_info(ctx)
    result = estimate_credit_need(store, case["case_id"], case_override=case)
    if ctx.session is None:
        return result
    repay = {k: result.get(k) for k in ("dscr", "forecast_revenue", "revenue_basis")}
    return cw.record(ctx, "estimate_credit_need", result, section_data={"c7_need": result, "c8_repayment": repay})


def summarize(r: dict) -> str:
    return (f"週轉金建議上限 NT${r.get('wc_cap', 0):,}（申請為上限的 {r.get('request_to_cap', 0):.0%}），"
            f"營授比 {r.get('loan_to_revenue', 0):.1%}，營收依據 {r.get('revenue_basis')}")


TOOL = Tool(
    name="estimate_credit_need",
    description="試算合理的週轉金需求與建議上限（營運週轉天數 DSO＋DIO－DPO × 預估日營收，扣現有短期借款與超額現金；有 X-01／X-02 疑點時改用 401 推估營收）、營授比、中長期案件的 DSCR。每個中間值都附公式。",
    input_schema={"type": "object", "properties": {}},
    requires_confirmation=False, handler=handler, summarize=summarize,
)
