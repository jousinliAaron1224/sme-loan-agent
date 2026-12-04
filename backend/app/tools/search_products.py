"""流程 B：商品篩選（F-22）。"""
from __future__ import annotations

from ..wealth import workbench as wb
from .registry import Tool, ToolContext

FIELDS = ("max_rr", "asset_classes", "currencies", "distribution", "max_lockup_months", "max_maturity_months",
          "max_redemption_days", "exclude")


def handler(args: dict, ctx: ToolContext) -> dict:
    from ..wealth.screening import search_products
    store, _, _ = wb.client_info(ctx)
    products = search_products(store, **{k: args[k] for k in FIELDS if k in args})
    return {"count": len(products), "products": products}


def summarize(r: dict) -> str:
    return f"{r['count']} 檔：" + "、".join(p["product_id"] for p in r["products"][:8])


TOOL = Tool(
    name="search_products",
    description="依條件篩選商品貨架：RR 上限、資產類別、幣別、配息、最長閉鎖期／到期月數、贖回天數、排除清單。回傳商品資料與對應的商品說明書 doc_id。",
    input_schema={"type": "object", "properties": {
        "max_rr": {"type": "integer", "minimum": 1, "maximum": 5},
        "asset_classes": {"type": "array", "items": {"type": "string", "enum": ["cash", "bond", "multi_asset", "equity", "commodity", "structured", "deposit"]}},
        "currencies": {"type": "array", "items": {"type": "string"}},
        "distribution": {"type": "string", "enum": ["none", "monthly"]},
        "max_lockup_months": {"type": "integer"}, "max_maturity_months": {"type": "integer"},
        "max_redemption_days": {"type": "integer"},
        "exclude": {"type": "array", "items": {"type": "string"}, "description": "排除的商品代號"},
    }},
    requires_confirmation=False, handler=handler, summarize=summarize,
)
