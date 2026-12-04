"""示範工具：查近期交易。"""
from __future__ import annotations

from .registry import Tool, ToolContext


def handler(args: dict, ctx: ToolContext) -> dict:
    days = max(1, min(int(args.get("days") or 30), 186))
    limit = max(1, min(int(args.get("limit") or 15), 100))
    rows = ctx.store.transactions_for(ctx.customer_id, args.get("account_id"), days=days, category=args.get("category"))
    return {
        "as_of": ctx.store.as_of.isoformat(),
        "days": days,
        "total_count": len(rows),
        "returned": min(limit, len(rows)),
        "transactions": [
            {k: t[k] for k in ("date", "account_id", "amount", "category", "description", "counterparty", "balance_after")}
            for t in rows[:limit]
        ],
    }


def summarize(result: dict) -> str:
    return f"近 {result['days']} 天共 {result['total_count']} 筆，回傳最近 {result['returned']} 筆"


TOOL = Tool(
    name="get_recent_transactions",
    description="查詢目前客戶近期的交易明細（新到舊）。金額為負代表支出、正代表收入。",
    input_schema={
        "type": "object",
        "properties": {
            "days": {"type": "integer", "description": "往回查幾天，預設 30，最多 186"},
            "limit": {"type": "integer", "description": "最多回傳幾筆，預設 15，最多 100"},
            "account_id": {"type": "string", "description": "只查某個帳戶；不填代表全部帳戶"},
            "category": {"type": "string", "description": "只看某個類別，例如 餐飲、房租、進貨"},
        },
        "required": [],
    },
    requires_confirmation=False,
    handler=handler,
    summarize=summarize,
)
