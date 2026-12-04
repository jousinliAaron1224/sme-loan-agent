"""示範工具：計算月平均支出、收入與支出類別排行。"""
from __future__ import annotations

from collections import defaultdict
from datetime import timedelta

from .registry import Tool, ToolContext

# 這些類別是自己帳戶之間搬錢，不算支出
EXCLUDED = {"自動轉存"}


def handler(args: dict, ctx: ToolContext) -> dict:
    months = max(1, min(int(args.get("months") or 3), 6))
    as_of = ctx.store.as_of
    # 取最近 N 個完整月份（as_of 是月底）
    first = as_of.replace(day=1)
    for _ in range(months - 1):
        first = (first - timedelta(days=1)).replace(day=1)
    rows = [t for t in ctx.store.transactions_for(ctx.customer_id, args.get("account_id"))
            if t["date"] >= first.isoformat() and t["category"] not in EXCLUDED]

    by_month_out: dict[str, int] = defaultdict(int)
    by_month_in: dict[str, int] = defaultdict(int)
    by_cat: dict[str, int] = defaultdict(int)
    for t in rows:
        month = t["date"][:7]
        if t["amount"] < 0:
            by_month_out[month] += -t["amount"]
            by_cat[t["category"]] += -t["amount"]
        else:
            by_month_in[month] += t["amount"]

    total_out = sum(by_month_out.values())
    total_in = sum(by_month_in.values())
    top = sorted(by_cat.items(), key=lambda kv: kv[1], reverse=True)[:5]
    return {
        "period": f"{first.isoformat()} ~ {as_of.isoformat()}",
        "months": months,
        "monthly_spending": dict(sorted(by_month_out.items())),
        "monthly_income": dict(sorted(by_month_in.items())),
        "average_monthly_spending": round(total_out / months),
        "average_monthly_income": round(total_in / months),
        "average_monthly_net": round((total_in - total_out) / months),
        "top_categories": [
            {"category": c, "total": v, "monthly_average": round(v / months), "share": round(v / total_out, 3) if total_out else 0}
            for c, v in top
        ],
    }


def summarize(result: dict) -> str:
    top = result["top_categories"][0]["category"] if result["top_categories"] else "—"
    return f"近 {result['months']} 個月平均每月支出 NT${result['average_monthly_spending']:,}，最大類別：{top}"


TOOL = Tool(
    name="calculate_spending_stats",
    description="計算目前客戶最近幾個月的月平均支出、月平均收入、每月淨額與支出類別排行（前 5 名）。",
    input_schema={
        "type": "object",
        "properties": {
            "months": {"type": "integer", "description": "最近幾個完整月份，預設 3，最多 6"},
            "account_id": {"type": "string", "description": "只算某個帳戶；不填代表全部帳戶"},
        },
        "required": [],
    },
    requires_confirmation=False,
    handler=handler,
    summarize=summarize,
)
