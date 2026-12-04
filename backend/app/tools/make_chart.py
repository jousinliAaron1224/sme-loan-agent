"""流程 E：圖表規格（F-165，純程式；app.research.charts）。前端用 SVG 畫；圖表 ID（CH-xx）也是事實，可以被引用。"""
from __future__ import annotations

from ..bank.store import BankError
from . import research_workbench as rw
from .registry import Tool, ToolContext


def handler(args: dict, ctx: ToolContext) -> dict:
    from ..research.charts import chart_fact, make_chart
    from ..research.store import ResearchError
    r = rw.report_of(ctx)
    try:
        spec = make_chart(str(args.get("preset") or ""), r.as_of, rw.rstore(), args.get("series_ids"), args.get("title"))
    except ResearchError as exc:
        raise BankError(str(exc)) from exc
    r.charts = [c for c in r.charts if c.chart_id != spec.chart_id] + [spec]
    r.add_facts([chart_fact(spec)])
    return rw.with_events(r, "make_chart", spec.public(), [rw.section_event(r, ["s2"])])


TOOL = Tool(
    name="make_chart",
    description="【流程 E 投研】產生圖表規格（純程式；前端畫 SVG）。preset：returns（1 個月與年初至今報酬）、returns_1m（1 個月報酬排序）、"
                "cumulative（近 12 個月累積報酬，可給 series_ids）、zscore（本月偏離幾個標準差）。回傳 chart_id（CH-xx）可當出處。",
    input_schema={"type": "object", "properties": {"preset": {"type": "string", "enum": ["returns", "returns_1m", "cumulative", "zscore"]},
                                                   "series_ids": {"type": "array", "items": {"type": "string"}},
                                                   "title": {"type": "string"}}, "required": ["preset"]},
    requires_confirmation=False, handler=handler,
    summarize=lambda res: f"{res.get('chart_id')} {res.get('title', '')}",
)
