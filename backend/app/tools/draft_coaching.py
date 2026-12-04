"""流程 F（F-196）：輔導卡草稿（Agent 依扣分項與發現寫；主管按「送輔導」才生效）。"""
from __future__ import annotations

from ..service_qa import engine
from .registry import Tool, ToolContext


def handler(args: dict, ctx: ToolContext) -> dict:
    cid = engine.call_id_of(args, ctx)
    card = engine.draft_coaching(cid, args.get("items") or [], str(args.get("note") or ""))
    c = engine.get_store().call(cid)
    return {"status": "drafted", "coaching": card.public(), "score": c.score,
            "risk": c.risk.public()["level"] if c.risk else None}


TOOL = Tool(
    name="draft_coaching",
    description=("寫一通通話的輔導卡草稿（給客服人員）：每項寫問題、原句與時間（照抄逐字稿）、建議說法、可以直接講的範例句。"
                 "只有扣分或有 AI 發現才寫。只是草稿：主管按「送輔導」才生效，你不能自己送。"),
    input_schema={"type": "object", "properties": {
        "call_id": {"type": "string", "description": "通話編號，例如 QA-03；沒給就用目前這通"},
        "items": {"type": "array", "items": {"type": "object", "properties": {
            "rule_id": {"type": "string", "description": "對應的規則，例如 R-QA02；AI 判讀的項目可不填"},
            "category": {"type": "string"},
            "problem": {"type": "string", "description": "哪裡做錯（一句）"},
            "quote": {"type": "string", "description": "逐字稿原句"},
            "time": {"type": "string", "description": "原句時間 mm:ss"},
            "suggestion": {"type": "string", "description": "建議說法"},
            "example": {"type": "string", "description": "範例句（客服可以直接講）"}},
            "required": ["problem", "suggestion", "example"]}},
        "note": {"type": "string", "description": "給客服人員的一兩句話"}},
        "required": ["items"]},
    requires_confirmation=False, handler=handler,
    summarize=lambda r: f"輔導卡草稿 {len(r['coaching']['items'])} 項（分數 {r['score']}、風險 {r['risk']}）",
)
