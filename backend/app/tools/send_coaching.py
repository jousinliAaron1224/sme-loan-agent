"""流程 F（F-196）：送輔導。會跳確認卡，客服主管按確認才生效（鐵律 3、27）；handler 用 ctx.session.actor 檢查角色。"""
from __future__ import annotations

from ..service_qa import engine
from .registry import Tool, ToolContext


def describe_action(args: dict, ctx: ToolContext) -> dict:
    cid = engine.call_id_of(args, ctx)
    engine.check_supervisor(getattr(ctx.session, "actor", None))
    c = engine.get_store().call(cid)
    if c.coaching is None or not c.coaching.items:
        raise engine.QAError("這通還沒有輔導卡")
    if c.coaching.status == "sent":
        raise engine.QAError("輔導卡已經送出")
    fields = [{"label": "通話", "value": f"{c.call_id} {c.topic}"},
              {"label": "客服人員", "value": f"{c.agent_id} {c.agent_name}"},
              {"label": "分數／風險", "value": f"{c.score}／{c.risk.public()['level'] if c.risk else '—'}"},
              {"label": "輔導項目", "value": "；".join(i.problem for i in c.coaching.items)},
              {"label": "送出後", "value": "輔導卡生效並通知客服人員；只做輔導，不做懲處；系統不會聯絡客戶"}]
    return {"title": "送輔導卡給客服人員", "fields": fields}


def handler(args: dict, ctx: ToolContext) -> dict:
    cid = engine.call_id_of(args, ctx)
    card = engine.send_coaching(cid, getattr(ctx.session, "actor", None))
    return {"status": "sent", "call_id": cid, "coaching": card.public(),
            "_events": [{"type": "coaching_sent", "call_id": cid, "coaching": card.public()}]}


TOOL = Tool(
    name="send_coaching",
    description="把輔導卡送給客服人員（會跳確認卡，客服主管按確認才送出）。只在主管明確說「送輔導」時呼叫。",
    input_schema={"type": "object", "properties": {"call_id": {"type": "string", "description": "通話編號，例如 QA-03；沒給就用目前這通"}}},
    requires_confirmation=True, handler=handler, describe_action=describe_action,
    summarize=lambda r: f"已送出 {r['call_id']} 的輔導卡",
)
