"""示範工具：轉帳給約定收款人。會動到錢 → requires_confirmation=True（架構鐵律 3）。"""
from __future__ import annotations

from .registry import Tool, ToolContext


def _amount(args: dict) -> int:
    try:
        return int(args.get("amount"))
    except (TypeError, ValueError):
        return 0


def describe_action(args: dict, ctx: ToolContext) -> dict:
    # check_transfer 不合法時丟 BankError → 不跳確認卡，直接把錯誤回給 Agent
    account, payee = ctx.store.check_transfer(ctx.customer_id, args.get("from_account_id"), args.get("payee", ""), _amount(args))
    amount = _amount(args)
    return {
        "title": "確認轉帳",
        "fields": [
            {"label": "轉出帳戶", "value": f"{account['type']} {account['account_number']}"},
            {"label": "目前餘額", "value": f"NT${account['balance']:,}"},
            {"label": "收款人", "value": f"{payee['name']}（{payee['bank']} {payee['account_number']}）"},
            {"label": "金額", "value": f"NT${amount:,}"},
            {"label": "轉帳後餘額", "value": f"NT${account['balance'] - amount:,}"},
            {"label": "備註", "value": args.get("memo") or "—"},
        ],
    }


def handler(args: dict, ctx: ToolContext) -> dict:
    done = ctx.store.transfer(ctx.customer_id, args.get("from_account_id"), args.get("payee", ""), _amount(args), args.get("memo", ""))
    return {
        "status": "completed",
        "transaction_id": done["transaction"]["txn_id"],
        "amount": -done["transaction"]["amount"],
        "payee": done["payee"]["name"],
        "from_account": done["from_account"]["account_number"],
        "balance_after": done["from_account"]["balance"],
    }


def summarize(result: dict) -> str:
    if result.get("status") == "completed":
        return f"已轉 NT${result['amount']:,} 給 {result['payee']}，餘額 NT${result['balance_after']:,}"
    return "使用者取消，沒有轉帳"


TOOL = Tool(
    name="transfer_funds",
    description="從目前客戶的帳戶轉帳給約定收款人（新台幣）。執行前系統會請使用者在畫面上確認；使用者可能會取消。",
    input_schema={
        "type": "object",
        "properties": {
            "payee": {"type": "string", "description": "約定收款人的名稱或 payee_id（先用 list_payees 查）"},
            "amount": {"type": "integer", "description": "金額（新台幣元，正整數）"},
            "from_account_id": {"type": "string", "description": "轉出帳戶 ID；不填用第一個活期帳戶"},
            "memo": {"type": "string", "description": "備註"},
        },
        "required": ["payee", "amount"],
    },
    requires_confirmation=True,
    handler=handler,
    summarize=summarize,
    describe_action=describe_action,
)
