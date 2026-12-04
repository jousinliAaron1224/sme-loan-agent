"""流程 E：顯著變動（F-163，純程式；計算在 app.research.moves）：本月報酬偏離過去 60 個月 2σ（工程預設）＋組合訊號。"""
from __future__ import annotations

from . import research_workbench as rw
from .registry import Tool, ToolContext


def handler(args: dict, ctx: ToolContext) -> dict:
    from ..research.moves import detect_moves, moves_from_result
    from ..research.types import Fact
    r = rw.report_of(ctx)
    res = detect_moves(r.as_of, rw.rstore())
    r.moves = moves_from_result(res)
    r.add_facts([Fact(**f) for f in res["facts"]])
    out = {k: v for k, v in res.items() if k not in ("facts", "checked")}
    return rw.with_events(r, "detect_moves", out, [rw.section_event(r, ["s4"])])


def summarize(res: dict) -> str:
    moves = res.get("moves", [])
    return f"{len(moves)} 個顯著變動" + ("：" + "、".join(m["label"] for m in moves[:3]) if moves else "")


TOOL = Tool(
    name="detect_moves",
    description="【流程 E 投研】顯著變動偵測（純程式）：本月報酬偏離過去 60 個月平均超過 2 個標準差的列為顯著變動（MV-xx），另有組合訊號（股債同跌等）。",
    input_schema={"type": "object", "properties": {}},
    requires_confirmation=False, handler=handler, summarize=summarize,
)
