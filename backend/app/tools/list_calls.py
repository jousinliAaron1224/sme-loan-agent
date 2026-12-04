"""流程 F：今天的通話清單＋分數＋風險＋批次摘要（README 18.5）。"""
from __future__ import annotations

from ..service_qa import engine
from ..service_qa.store import get_store
from .registry import Tool, ToolContext


def handler(args: dict, ctx: ToolContext) -> dict:
    st = get_store()
    return {"calls": [c.summary() for c in st.calls()], "summary": engine.summary(st)}


TOOL = Tool(
    name="list_calls",
    description="列出今天要品檢的客服通話（通話編號、客服、類型、時間、分數、客訴風險、未通過的規則）與批次摘要。分數與風險由程式算。",
    input_schema={"type": "object", "properties": {}},
    requires_confirmation=False, handler=handler,
    summarize=lambda r: f"{len(r.get('calls', []))} 通通話，已品檢 {r.get('summary', {}).get('scored', 0)} 通",
)
