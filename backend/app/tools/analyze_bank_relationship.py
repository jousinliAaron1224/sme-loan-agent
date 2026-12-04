"""流程 A：往來實績（F-56）。本行帳戶月入帳、出帳、日均餘額、餘額驟降月份、既有貸款與繳款。"""
from __future__ import annotations

from ..credit import workbench as cw
from .registry import Tool, ToolContext


def handler(args: dict, ctx: ToolContext) -> dict:
    from ..credit.relationship import analyze_bank_relationship
    store, case, _ = cw.case_info(ctx)
    result = analyze_bank_relationship(store, case["case_id"])
    return cw.record(ctx, "analyze_bank_relationship", result, section_data={"c5_relationship": result}) if ctx.session is not None else result


def summarize(r: dict) -> str:
    g = r.get("inflow_growth_2025")
    return (f"本行入帳 2025 比 2024 {g:+.1%}" if isinstance(g, (int, float)) else "本行往來實績") + \
        f"；既有貸款 {len(r.get('loans', []))} 筆"


TOOL = Tool(
    name="analyze_bank_relationship",
    description="分析借戶在本行的往來實績：每月入帳與出帳、日均餘額、餘額驟降的月份、既有貸款與繳款紀錄、本行短期借款。",
    input_schema={"type": "object", "properties": {}},
    requires_confirmation=False, handler=handler, summarize=summarize,
)
