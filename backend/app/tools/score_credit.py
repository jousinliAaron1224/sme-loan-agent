"""流程 A：5P 與內部評等（F-61，README 13.5.5）。每個 P 依規則給分並附證據，加權得出內部評等 1～10（示範內規、工程預設權重）。"""
from __future__ import annotations

from ..credit import workbench as cw
from .registry import Tool, ToolContext


def handler(args: dict, ctx: ToolContext) -> dict:
    from ..credit.scoring import score_credit
    store, case, _ = cw.case_info(ctx)
    r = cw.report(ctx) if ctx.session is not None else None
    result = score_credit(store, case["case_id"], cw.engine_results(store, case, r))
    return cw.record(ctx, "score_credit", result, section_data={"c10_score": result}) if r is not None else result


def summarize(r: dict) -> str:
    return f"5P 總分 {r.get('total')}，內部評等 {r.get('rating')}，示範利率區間 {r.get('rate_band')}"


TOOL = Tool(
    name="score_credit",
    description="做 5P 評估（借款戶、資金用途、還款來源、債權保障、授信展望）與內部評等 1～10（1 最好）。每項得分都有理由與證據；評分表要放進報告第 10 段。",
    input_schema={"type": "object", "properties": {}},
    requires_confirmation=False, handler=handler, summarize=summarize,
)
