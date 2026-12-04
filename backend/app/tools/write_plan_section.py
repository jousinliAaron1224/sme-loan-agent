"""流程 D：寫企劃書的文字段落（F-136）。數字追溯（數字一定要在工具結果找得到）、禁用語、引用檢查；沒過就退回（T-HN-099）。
表格與數字段落（封面、三～六）由程式產生，Agent 只能寫 background、audience、schedule、risks。"""
from __future__ import annotations

from . import marketing_workbench as mw
from .registry import Tool, ToolContext


def handler(args: dict, ctx: ToolContext) -> dict:
    camp, ex = mw.campaign_of(ctx)
    mw.require_editable(camp)
    sid, text = args.get("section_id", ""), str(args.get("text", "")).strip()
    if sid not in mw.WRITABLE:
        return {"status": "rejected", "section_id": sid,
                "problems": [{"kind": "section", "rule_id": "", "text": sid,
                              "message": f"企劃書沒有可寫的段落 {sid}；可寫：{'、'.join(mw.WRITABLE)}"}]}
    if ctx.session is not None:
        ex.citations.update(getattr(ctx.session, "turn_passages", {}) or {})
    problems = mw.check_plan_text(ex, text)
    if problems:
        return {"status": "rejected", "section_id": sid, "problems": problems}
    mw.save_section(camp, sid, text, "ai")
    return {"status": "saved", "section_id": sid, "problems": [], "_events": [mw.mark_step(camp, 5)]}


def summarize(r: dict) -> str:
    if r["status"] == "rejected":
        return f"{r['section_id']} 退回：" + "；".join(x["message"] for x in r["problems"][:2])
    return f"{r['section_id']} 已寫入"


TOOL = Tool(
    name="write_plan_section",
    description="把一段文字寫進企劃書。section_id：background 背景與目標、audience 目標客群說明、schedule 執行時程與分工、risks 風險與注意事項（引用內規）。其他段落（封面、名單與合規篩選、商品與適合度、通路與文案、預估成效）由程式產生。文字裡的數字必須來自工具結果；預估要寫「預估」；不能有保本、保證獲利類用語；引用只能用搜過的段落 ID。沒過會退回並說明原因。",
    input_schema={"type": "object", "properties": {
        "section_id": {"type": "string", "enum": list(mw.WRITABLE)},
        "text": {"type": "string"},
    }, "required": ["section_id", "text"]},
    requires_confirmation=False, handler=handler, summarize=summarize,
)
