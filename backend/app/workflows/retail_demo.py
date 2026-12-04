"""流程 R：個人銀行示範（既有的查帳、支出分析、轉帳）。"""
from __future__ import annotations

from ..agent.prompts import system_prompt as _retail_prompt
from . import Workflow


def _prompt(store, session) -> str:
    return _retail_prompt(store, session.customer_id)


WORKFLOW = Workflow(
    workflow_id="retail_demo",
    name="流程 R：個人銀行示範",
    description="客戶查餘額、分析支出、轉帳（動到錢先跳確認卡）",
    user_role="customer",
    tools=("get_account_balance", "get_recent_transactions", "calculate_spending_stats", "list_payees",
           "transfer_funds"),
    system_prompt=_prompt,
)
