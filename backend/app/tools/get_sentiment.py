"""流程 F（F-194）：客戶發言的情緒曲線（沿用 F-37 Comprehend；mock 用 data/service_qa/sentiment/ 的 fixture）。"""
from __future__ import annotations

from ..service_qa import engine
from .registry import Tool, ToolContext


def handler(args: dict, ctx: ToolContext) -> dict:
    cid = engine.call_id_of(args, ctx)
    s = engine.compute_sentiment(cid)
    c = engine.get_store().call(cid)
    return {"call_id": cid, "sentiment": s.public(), "risk_detail": c.risk.public() if c.risk else None}


TOOL = Tool(
    name="get_sentiment",
    description="算一通通話裡客戶每段發言的情緒（Amazon Comprehend；示範模式用固定結果），標出負面段落。只標客戶的發言。",
    input_schema={"type": "object", "properties": {"call_id": {"type": "string", "description": "通話編號，例如 QA-03；沒給就用目前這通"}}},
    requires_confirmation=False, handler=handler,
    summarize=lambda r: f"客戶負面發言 {r['sentiment']['negative_count']} 段（Comprehend {r['sentiment']['mode']}）",
)
