"""流程 B：持有部位健檢（F-21）。全部由程式算（app.wealth.analytics）。"""
from __future__ import annotations

from ..wealth import workbench as wb
from .registry import Tool, ToolContext


def handler(args: dict, ctx: ToolContext) -> dict:
    from ..wealth.analytics import analyze_portfolio
    store, _, _ = wb.client_info(ctx)
    result = analyze_portfolio(ctx.customer_id, store)
    return wb.record(ctx, "analyze_portfolio", result, section_data={"s2_health": result})


def summarize(r: dict) -> str:
    prr = r.get("prr")
    prr = prr.get("prr") if isinstance(prr, dict) else prr
    over = r.get("over_limit") or r.get("over_limit_products") or []
    return f"現況 PRR {prr}；超出等級 {len(over)} 檔"


TOOL = Tool(
    name="analyze_portfolio",
    description="現況健檢：配置（資產類別、地區、幣別）、PRR、超出客戶等級的商品、集中度、歷史表現（年化報酬、波動、最大回撤、最差 12 個月）、年費用、流動性。",
    input_schema={"type": "object", "properties": {}, "additionalProperties": False},
    requires_confirmation=False, handler=handler, summarize=summarize,
)
