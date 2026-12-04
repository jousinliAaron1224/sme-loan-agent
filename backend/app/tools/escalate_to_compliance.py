"""流程 F（F-196）：有不當推銷話術的通話轉流程 C 法遵（POST /api/compliance/reviews 共用關卡，source_workflow=service_qa）。"""
from __future__ import annotations

from ..service_qa import engine
from .registry import Tool, ToolContext


def handler(args: dict, ctx: ToolContext) -> dict:
    cid = engine.call_id_of(args, ctx)
    esc = engine.escalate(cid, getattr(ctx.session, "actor", None), note=str(args.get("note") or ""))
    return {"status": "escalated", "call_id": cid, "escalation": esc.public()}


TOOL = Tool(
    name="escalate_to_compliance",
    description="把有不當推銷或禁用語的通話那段逐字稿（已遮罩）送流程 C 法遵審查。只在主管說要「轉法遵」時呼叫。",
    input_schema={"type": "object", "properties": {"call_id": {"type": "string", "description": "通話編號，例如 QA-03；沒給就用目前這通"}, "note": {"type": "string", "description": "主管備註"}}},
    requires_confirmation=False, handler=handler,
    summarize=lambda r: f"已轉法遵：{r['escalation']['case_id']}",
)
