"""流程 F（F-192）：評分表程式檢核 R-QA01～R-QA06（純程式，不經模型）。"""
from __future__ import annotations

from ..service_qa import engine
from .registry import Tool, ToolContext


def handler(args: dict, ctx: ToolContext) -> dict:
    c = engine.run_rules(engine.call_id_of(args, ctx))
    return {"call_id": c.call_id, "score": c.score, "rules": [r.public() for r in c.rules],
            "note": "分數由程式依評分表算，你不能改；R-QA05 是 suspect 時，請確認是否真的是不當推銷，是的話用 add_qa_finding（category=improper_sales）附原句與時間。"}


def summarize(r: dict) -> str:
    bad = [x["rule_id"] for x in r["rules"] if x["status"] == "fail"]
    sus = [x["rule_id"] for x in r["rules"] if x["status"] == "suspect"]
    return f"程式分數 {r['score']}｜未通過 {'、'.join(bad) or '無'}" + (f"｜待 AI 確認 {'、'.join(sus)}" if sus else "")


TOOL = Tool(
    name="run_scorecard",
    description="跑評分表程式檢核 R-QA01～R-QA06（開場、身分核對在先、禁用語、結尾、不當推銷、個資），每項回傳通過與否、時間點、原句。純程式；分數由程式算。",
    input_schema={"type": "object", "properties": {"call_id": {"type": "string", "description": "通話編號，例如 QA-03；沒給就用目前這通"}}},
    requires_confirmation=False, handler=handler, summarize=summarize,
)
