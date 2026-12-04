"""流程 B：建立配置方案（F-22）。Agent 給方案名稱與每檔權重，程式檢查加總、算 PRR、歷史指標、費用、流動性。

另外整理出給合規檢查用的 plan（plan-wealth-proposal.md 第 5 節）：建議方案中客戶已持有的商品標 keep、
其他標 new；客戶持有但方案沒有的商品列為 sells（整筆賣出）。
"""
from __future__ import annotations

from ..wealth import workbench as wb
from .registry import Tool, ToolContext

FUNDING = ["salary", "time_deposit_matured", "insurance_surrender", "loan", "inheritance", "other"]


def handler(args: dict, ctx: ToolContext) -> dict:
    from ..wealth.allocation import build_allocation
    store, client, _ = wb.client_info(ctx)
    p = wb.proposal(ctx)
    wb.require_editable(p)
    holdings = store.holdings(ctx.customer_id)
    demand = sum(h["amount_twd"] for h in holdings if h.get("deposit_type") == "demand")
    keep_cash = int(args.get("keep_deposits_twd", demand))
    total = int(args.get("total_amount") or (client["investable_assets"] - keep_cash))
    weights = {k: float(v) for k, v in args["weights"].items()}
    result = build_allocation(store, client, args["name"], weights, total)
    plan_id = f"P{len(p.plans) + 1}"
    result["plan_id"] = plan_id
    held = {h["product_id"] for h in holdings if h.get("product_id") not in (None, "deposit")}
    items = [{"product_id": pid, "weight": w, "amount_twd": round(total * w),
              "action": "keep" if pid in held else "new"} for pid, w in weights.items()]
    sells = [{"holding_id": h.get("holding_id"), "product_id": h["product_id"], "amount_twd": h["amount_twd"],
              "purchase_date": h.get("purchase_date")}
             for h in holdings if h.get("product_id") not in (None, "deposit") and h["product_id"] not in weights]
    p.plan_inputs[plan_id] = {"plan_id": plan_id, "items": items, "sells": sells,
                              "funding_sources": args.get("funding_sources", []),
                              "remaining_deposits_twd": keep_cash}
    # 顯示用沿用引擎的 items／sells（含名稱、RR、費用）；合規檢查用上面的 plan_inputs
    result.update({"items": result.get("items") or items, "sells": result.get("sells", sells),
                   "remaining_deposits_twd": keep_cash, "total_amount": total})
    p.plans[plan_id] = result
    p.recommended_plan_id = plan_id
    p.edits_since_check = True
    plans_view = {"plans": list(p.plans.values()), "recommended_plan_id": plan_id}
    products = [store.product(i["product_id"]) for i in items if i["product_id"] != "deposit"]
    return wb.record(ctx, "build_allocation", result,
                     section_data={"s4_plans": plans_view, "s5_products": {"plan_id": plan_id, "products": products}})


def summarize(r: dict) -> str:
    prr = r.get("prr")
    prr = prr.get("prr") if isinstance(prr, dict) else prr
    return f"{r['plan_id']}「{r.get('name', '')}」：{len(r['items'])} 檔，PRR {prr}，賣出 {len(r['sells'])} 筆"


TOOL = Tool(
    name="build_allocation",
    description="建立一個配置方案（每次呼叫產生新的 plan_id，最新的就是建議方案）。weights 是 {商品代號: 權重小數}，加總要 1。程式會算 PRR、歷史年化報酬與波動、最大回撤、最差 12 個月、年費用、流動性。funding_sources 填這筆投資的資金來源（例如定存到期轉投資填 time_deposit_matured）。",
    input_schema={"type": "object", "properties": {
        "name": {"type": "string", "description": "方案名稱，例如「穩健收益版」"},
        "weights": {"type": "object", "additionalProperties": {"type": "number"}, "description": "{\"WP-013\": 0.25, …}"},
        "total_amount": {"type": "number", "description": "投入總金額；沒填 = 可投資資產扣掉保留的活存"},
        "keep_deposits_twd": {"type": "number", "description": "保留不投入的存款；沒填 = 目前活存"},
        "funding_sources": {"type": "array", "items": {"type": "string", "enum": FUNDING}},
    }, "required": ["name", "weights"]},
    requires_confirmation=False, handler=handler, summarize=summarize,
)
