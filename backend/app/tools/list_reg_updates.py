"""流程 C2：法規動態清單（F-112）。"""
from __future__ import annotations

from . import _compliance_common as cc
from .registry import Tool, ToolContext


def handler(args: dict, ctx: ToolContext) -> dict:
    rows = [{"reg_id": r.reg_id, "source": r.source, "title": r.title, "date": r.date, "status": r.status,
             "impact": r.impact or "未分析", "obligations": len(r.obligations)} for r in cc.cp_store().reg_updates()]
    return {"count": len(rows), "reg_updates": rows}


def summarize(r: dict) -> str:
    return f"法規動態 {r['count']} 則"


TOOL = Tool(
    name="list_reg_updates",
    description="列出法規動態（金管會、公會、草案預告、函令、裁罰、新聞稿）：編號、來源、標題、日期、分析狀態與影響度。",
    input_schema={"type": "object", "properties": {}},
    requires_confirmation=False, handler=handler, summarize=summarize,
)
