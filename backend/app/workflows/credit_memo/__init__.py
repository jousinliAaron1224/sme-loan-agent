"""流程 A：授信報告 Agent（行員 AI 工作台，使用者是企金 RM）。README 第 13 節；提示詞在 prompts.py，AI 審查員在 reviewer_prompt.py。"""
from __future__ import annotations

from .. import Workflow
from .prompts import system_prompt

TOOLS = ("get_credit_case", "get_borrower_profile", "check_documents", "get_external_checks", "analyze_financials",
         "analyze_bank_relationship", "cross_validate", "estimate_credit_need", "evaluate_collateral", "score_credit",
         "search_bank_docs", "propose_terms", "write_section", "check_credit_compliance", "request_ai_review",
         "answer_review_question", "submit_credit_case", "update_credit_case")

WORKFLOW = Workflow(
    workflow_id="credit_memo",
    name="流程 A：授信報告 Agent",
    description="RM 選授信案件 → Agent 查文件、財務分析、三流交叉驗證、額度試算、5P 評等、合規檢查並自我修正 → AI 審查員提問 → RM 回覆後送審查部",
    user_role="rm",
    tools=TOOLS,
    system_prompt=system_prompt,
    samples=("幫我做這件的授信報告", "RM 已回覆審查員的問題，請更新報告並送審", "客戶同意以定存質押",
             "送審", "利害關係人可以承作無擔保授信嗎？"),
    max_steps=48,  # 完整報告約 30 次工具呼叫（含 BLOCK 後修正）
)
