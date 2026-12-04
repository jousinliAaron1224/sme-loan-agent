"""流程 E：市場快照（F-162，純程式；計算在 app.research.snapshot）。每個數字是一筆事實（D-<序列>-<指標>），寫作時當出處。"""
from __future__ import annotations

from . import research_workbench as rw
from .registry import Tool, ToolContext


def handler(args: dict, ctx: ToolContext) -> dict:
    from ..research.snapshot import get_market_snapshot, snapshot_facts
    r = rw.report_of(ctx)
    snap = get_market_snapshot(r.as_of, rw.rstore())
    r.add_facts(snapshot_facts(snap))
    rw.extra(r)["snapshot"] = snap
    res = {k: v for k, v in snap.items() if k != "facts"}
    return rw.with_events(r, "get_market_snapshot", res, [rw.section_event(r, ["s2"])])


TOOL = Tool(
    name="get_market_snapshot",
    description="【流程 E 投研】市場快照（純程式）：各指數與匯率的 1 個月、3 個月、年初至今、1 年報酬，1 年波動、最大回撤、本月排名（報酬是小數）。"
                "每列的 fact_ids（例如 D-GL_IG-1M）是出處，寫事實句時用 [D-GL_IG-1M] 標。",
    input_schema={"type": "object", "properties": {}},
    requires_confirmation=False, handler=handler,
    summarize=lambda res: f"{res.get('series_count')} 條序列，基準日 {res.get('as_of')}",
)
