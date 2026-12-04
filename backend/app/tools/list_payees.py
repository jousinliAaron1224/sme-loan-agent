"""示範工具：查約定收款人（轉帳前用）。"""
from __future__ import annotations

from .registry import Tool, ToolContext


def handler(args: dict, ctx: ToolContext) -> dict:
    return {"payees": ctx.store.get_customer(ctx.customer_id).get("payees", [])}


def summarize(result: dict) -> str:
    return "、".join(p["name"] for p in result["payees"]) or "沒有約定收款人"


TOOL = Tool(
    name="list_payees",
    description="列出目前客戶的約定收款人（只能轉帳給約定收款人）。",
    input_schema={"type": "object", "properties": {}, "required": []},
    requires_confirmation=False,
    handler=handler,
    summarize=summarize,
)
