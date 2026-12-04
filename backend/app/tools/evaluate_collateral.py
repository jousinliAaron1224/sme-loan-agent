"""流程 A：擔保與信保（F-60）。擔保品估值 × 示範放款成數＝放款值；中小企業認定與信保成數；保證人。"""
from __future__ import annotations

from ..credit import workbench as cw
from .registry import Tool, ToolContext


def handler(args: dict, ctx: ToolContext) -> dict:
    from ..credit.collateral import evaluate_collateral
    from ..credit.masking import mask_obj
    store, case, _ = cw.case_info(ctx)
    result = mask_obj(evaluate_collateral(store, case["case_id"], case_override=case))
    return cw.record(ctx, "evaluate_collateral", result, section_data={"c9_collateral": result}) if ctx.session is not None else result


def summarize(r: dict) -> str:
    sme = r.get("sme") or {}
    return (f"擔保放款值 NT${r.get('collateral_loan_value', 0):,}；"
            + (f"信保 {r.get('guarantee_ratio', 0):.0%}" if r.get("sme_guarantee_requested") else "未申請信保")
            + f"；中小企業：{'是' if sme.get('eligible') else '否'}")


TOOL = Tool(
    name="evaluate_collateral",
    description="評估擔保與信保：擔保品估值 × 示範放款成數＝放款值、是否符合中小企業認定與信保送保條件、信保成數與保證金額、保證人。",
    input_schema={"type": "object", "properties": {}},
    requires_confirmation=False, handler=handler, summarize=summarize,
)
