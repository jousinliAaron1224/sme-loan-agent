"""流程 E：總經數據查詢（F-164）。虛構總經（data/research/macro.json），每項有 ID（MC-xx）當出處。"""
from __future__ import annotations

from . import research_workbench as rw
from .registry import Tool, ToolContext


def handler(args: dict, ctx: ToolContext) -> dict:
    r = rw.report_of(ctx)
    ids = set(args.get("indicator_ids") or [])
    rows = [m for m in rw.rstore().macro() if (not ids or m["indicator_id"] in ids) and str(m.get("released_on", "")) <= r.as_of]
    return rw.with_events(r, "get_macro", {"as_of": r.as_of, "indicators": rows}, [rw.section_event(r, ["s3"])])


TOOL = Tool(
    name="get_macro",
    description="【流程 E 投研】查虛構總經數據（indicator_id 如 MC-01 示範美國 CPI 年增率）：最新值、前值、變動、公布日。寫事實句時用 [MC-01] 標出處。",
    input_schema={"type": "object", "properties": {"indicator_ids": {"type": "array", "items": {"type": "string"}}}},
    requires_confirmation=False, handler=handler,
    summarize=lambda res: f"{len(res['indicators'])} 項總經數據",
)
