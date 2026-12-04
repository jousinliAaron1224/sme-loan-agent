"""流程 E：規則檢查（F-168）。R-RS01～R-RS10 是純程式（app.research.rules.check_research），不經模型。
結果存進 Report.last_check（歷史在工作狀態），送 check_result 事件。有 BLOCK 時 Agent 修正（最多 3 輪），還有就交給研究員。"""
from __future__ import annotations

from . import research_workbench as rw
from .registry import Tool, ToolContext


def handler(args: dict, ctx: ToolContext) -> dict:
    r = rw.report_of(ctx)
    rw.require_editable(r)
    result = rw.run_check(r, "advisor")
    max_rounds = rw.rstore().policy.get("max_revision_rounds", 3)
    out = dict(result)
    out["revision_round"], out["max_revision_rounds"] = rw.extra(r)["revision_round"], max_rounds
    if result.get("block_count") and out["revision_round"] >= max_rounds:
        out["next"] = f"已修正 {max_rounds} 輪仍有 BLOCK：停止修改，把剩下的問題交給研究員決定。"
    elif result.get("block_count"):
        out["next"] = "有 BLOCK：用 write_report_section 改段落或 propose_house_view 補證據後再檢查。"
    else:
        out["next"] = "沒有 BLOCK：停在報告預覽，請研究員審閱後按「AI 審稿」。"
    events = [{"type": "check_result", "report_id": r.report_id, "result": result}]
    if result.get("block_count"):
        rw.extra(r)["progress"].pop(7, None)
        out["_events"] = events + [rw.section_event(r, [])]
        return out
    return rw.with_events(r, "check_research", out, events + [rw.section_event(r, [])])


def summarize(res: dict) -> str:
    if res.get("block_count"):
        return f"第 {res.get('round')} 次：BLOCK {'、'.join(res.get('blocks', []))}"
    return f"第 {res.get('round')} 次：沒有 BLOCK（WARN {res.get('warn_count', 0)}）"


TOOL = Tool(
    name="check_research",
    description="【流程 E 投研】規則檢查（純程式 R-RS01～R-RS10）：數字追溯、事實出處、資料日期、價位預測、確定性用語、觀點變更證據、商品適合度、必要聲明、觀點區不引入新事實、客戶版用語。"
                "初稿寫完一定要跑；有 BLOCK 就修正後再跑（最多 3 輪）。不能修改或忽略結果。",
    input_schema={"type": "object", "properties": {}},
    requires_confirmation=False, handler=handler, summarize=summarize,
)
