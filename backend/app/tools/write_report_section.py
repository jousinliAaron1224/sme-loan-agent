"""流程 E：寫月報段落（F-166，鐵律 25）。每段分「事實」（fact_text，每句標出處）與「研究員觀點」（view_text，不出現新數字）。
寫入前檢查數字追溯與出處 ID（沒過就退回）；價位預測、確定性用語等由 check_research 檢查。
研究員改字走 PATCH /api/research/reports/{id}/sections/{section_id}，用同一個檢查。"""
from __future__ import annotations

from . import research_workbench as rw
from .registry import Tool, ToolContext


def handler(args: dict, ctx: ToolContext) -> dict:
    r = rw.report_of(ctx)
    rw.require_editable(r)
    res = rw.apply_section(r, args["section_id"], args.get("fact_text", ""), args.get("view_text", ""), "agent")
    events = [] if res["status"] == "rejected" else [rw.section_event(r, [args["section_id"]])]
    return rw.with_events(r, "write_report_section", res, events)


def summarize(res: dict) -> str:
    if res["status"] == "rejected":
        return f"{res['section_id']} 退回：" + "；".join(p["message"] for p in res["problems"][:2])
    return f"{res['section_id']} 已寫入"


TOOL = Tool(
    name="write_report_section",
    description="【流程 E 投研】寫月報的一段。section_id：s1 一頁重點（3 點，每點事實＋出處）、s2 市場回顧、s3 總經與事件、s4 顯著變動的可能原因（不確定寫「原因待觀察」）、"
                "s5 資產觀點（觀點區寫變更理由）、s6 風險情境說明、s7 理專面談重點（3～5 點，只在理專版）。"
                "fact_text＝事實區（每句標出處 [N-11-03]／[MC-01]／[D-GL_IG-1M]）；view_text＝研究員觀點區（用「我們認為」「可能」，不出現新數字、不預測價位）。"
                "數字必須來自工具結果；出處 ID 要存在；沒過會退回並說明原因。",
    input_schema={"type": "object", "properties": {
        "section_id": {"type": "string", "enum": ["s1", "s2", "s3", "s4", "s5", "s6", "s7"]},
        "fact_text": {"type": "string"}, "view_text": {"type": "string"}}, "required": ["section_id"]},
    requires_confirmation=False, handler=handler, summarize=summarize,
)
