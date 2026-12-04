"""流程 D：商機建議（F-132，純程式；規則 OP-01～OP-05 在 marketing/opportunities.py）。"""
from __future__ import annotations

from . import marketing_workbench as mw
from .registry import Tool, ToolContext


def handler(args: dict, ctx: ToolContext) -> dict:
    ops = mw.opportunities()
    result = {"opportunities": ops, "count": len(ops), "as_of": mw.as_of()}
    if ctx.session is not None:
        mw.extra(ctx.customer_id).add_facts(result)
    return result


def summarize(r: dict) -> str:
    return f"{r['count']} 個商機：" + "、".join(f"{o.get('title')} {o.get('count')} 位" for o in r["opportunities"][:3])


TOOL = Tool(
    name="suggest_opportunities",
    description="列出程式依固定商機規則（OP-01 定存到期轉配置、OP-02 KYC 即將到期、OP-03 配置偏離、OP-04 新商品上架、OP-05 沉睡客戶）算出的商機卡：標題、人數、相關商品、原因、建議條件。純程式，不經模型。",
    input_schema={"type": "object", "properties": {}},
    requires_confirmation=False, handler=handler, summarize=summarize,
)
