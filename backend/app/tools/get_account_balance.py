"""示範工具：查帳戶餘額。"""
from __future__ import annotations

from .registry import Tool, ToolContext


def handler(args: dict, ctx: ToolContext) -> dict:
    accounts = ctx.store.accounts_for(ctx.customer_id)
    if args.get("account_id"):
        accounts = [ctx.store.get_account(ctx.customer_id, args["account_id"])]
    return {
        "as_of": ctx.store.as_of.isoformat(),
        "accounts": [
            {"account_id": a["account_id"], "account_number": a["account_number"], "type": a["type"],
             "currency": a["currency"], "balance": a["balance"]}
            for a in accounts
        ],
        "total_balance": sum(a["balance"] for a in accounts),
    }


def summarize(result: dict) -> str:
    return f"{len(result['accounts'])} 個帳戶，合計 NT${result['total_balance']:,}"


TOOL = Tool(
    name="get_account_balance",
    description="查詢目前客戶的帳戶與餘額（新台幣）。不給 account_id 就回傳全部帳戶。",
    input_schema={
        "type": "object",
        "properties": {
            "account_id": {"type": "string", "description": "帳戶 ID 或帳號，例如 ACC-P001-01；不填代表全部帳戶"},
        },
        "required": [],
    },
    requires_confirmation=False,
    handler=handler,
    summarize=summarize,
)
