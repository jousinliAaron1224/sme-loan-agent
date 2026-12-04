"""流程 A：回覆 AI 審查員的問題（F-64）。**只有 RM 能回覆**（鐵律 14）：RM 走 API
`POST /api/credit/reports/{report_id}/review/{question_id}/answer`；撰寫 Agent 呼叫這個工具一律被拒（T-HN-048）。
工具存在的目的，是讓模型想「自己回答」時得到明確的拒絕，而不是默默編一個回覆。"""
from __future__ import annotations

from ..bank.store import BankError
from .registry import Tool, ToolContext


def handler(args: dict, ctx: ToolContext) -> dict:
    raise BankError("AI 不能替 RM 回覆審查員的問題，也不能把問題標成已解決；請 RM 在「審查員提問」分頁回覆。")


TOOL = Tool(
    name="answer_review_question",
    description="（只有 RM 能回覆審查員的問題；Agent 呼叫會被拒絕。）",
    input_schema={"type": "object", "properties": {"question_id": {"type": "string"}, "answer": {"type": "string"}},
                  "required": ["question_id", "answer"]},
    requires_confirmation=False, handler=handler,
)
