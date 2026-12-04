"""流程 B：讀客戶持有部位與存款（F-21）。"""
from __future__ import annotations

import datetime as dt

from ..wealth import workbench as wb
from .registry import Tool, ToolContext


def _months(start: str, end: str) -> int:
    s, e = dt.date.fromisoformat(start), dt.date.fromisoformat(end)
    return (e.year - s.year) * 12 + e.month - s.month - (e.day < s.day)


def handler(args: dict, ctx: ToolContext) -> dict:
    store, c, _ = wb.client_info(ctx)
    as_of = str(store.as_of)
    rows = []
    for h in store.holdings(ctx.customer_id):
        row = dict(h)
        if h.get("product_id") and h["product_id"] != "deposit":
            p = store.product(h["product_id"])
            row.update({"name": p["name"], "rr": p["rr"], "asset_class": p["asset_class"], "doc_id": p["doc_id"]})
        else:
            row.update({"name": "活期存款" if h.get("deposit_type") == "demand" else "定期存款", "rr": None,
                        "asset_class": "deposit"})
        if h.get("purchase_date"):
            row["months_held"] = _months(h["purchase_date"], as_of)
        rows.append(row)
    total = sum(r["amount_twd"] for r in rows)
    return wb.record(ctx, "get_holdings", {"customer_id": ctx.customer_id, "as_of": as_of, "holdings": rows,
                                           "total_twd": total})


def summarize(r: dict) -> str:
    return f"{len(r['holdings'])} 筆部位，合計 NT${r['total_twd']:,}"


TOOL = Tool(
    name="get_holdings",
    description="讀目前客戶的持有部位與存款：商品代號、名稱、RR、資產類別、金額、成本、買進日、持有月數、資金來源、定存到期日。",
    input_schema={"type": "object", "properties": {}, "additionalProperties": False},
    requires_confirmation=False, handler=handler, summarize=summarize,
)
