"""流程 E：AI 審稿員（F-169，沿用流程 A request_ai_review 的機制、換一份提示詞）。經 LLM 閘道跑一次，**工具清單是空的**
（REVIEWER_TOOLS＝()，只讀、只提問），只看報告快照（research_workbench.reviewer_view）。格式不合時改用規則題目（source=rules）。
研究員在「審稿意見」卡片回覆（POST .../review/{q_id}/answer）；Agent 不能替研究員回答。"""
from __future__ import annotations

from ..bank.store import BankError
from . import research_workbench as rw
from .registry import Tool, ToolContext

REVIEWER_TOOLS = rw.REVIEWER_TOOLS


def review(r) -> dict:
    rw.require_editable(r)
    if not r.last_check:
        raise BankError("先跑 check_research；沒有 BLOCK 之後才請 AI 審稿員審稿")
    if r.last_check.get("block_count"):
        raise BankError("規則檢查還有 BLOCK：先修正，再請 AI 審稿員審稿")
    return rw.run_review(r)


def handler(args: dict, ctx: ToolContext) -> dict:
    r = rw.report_of(ctx)
    result = review(r)
    result["next"] = "把題目摘要告訴研究員，請研究員在「審稿意見」分頁逐題回覆或直接改段落；你不能替研究員回答。"
    result["_events"] = [{"type": "review_questions", "proposal_id": r.report_id, "report_id": r.report_id,
                          "questions": result["questions"]}, rw.section_event(r, [])]
    return result


TOOL = Tool(
    name="request_research_review",
    description="【流程 E 投研】請 AI 審稿員（資深研究主管角色、只讀）審這份月報，產出 3～6 個問題（嚴重度、段落、證據）。規則檢查沒有 BLOCK 後才能呼叫。題目由研究員回覆，你不能替研究員回答。",
    input_schema={"type": "object", "properties": {}},
    requires_confirmation=False, handler=handler,
    summarize=lambda res: f"AI 審稿員提出 {len(res['questions'])} 題（high {res['high_count']}）" + ("，規則產生" if res["source"] == "rules" else ""),
)
