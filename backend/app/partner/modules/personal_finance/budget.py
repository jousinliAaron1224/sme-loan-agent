"""可核對的月底收支推估、節省方案及存款目標。"""
from calendar import monthrange
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal, ROUND_CEILING, ROUND_HALF_UP

from ...state import ActionError
from . import ledger

EMPTY_PLAN = {"include_one_off": False, "goal": None, "reductions": {}}


def money(amount) -> float:
    return float(Decimal(str(amount)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def month_end(day: date) -> date:
    return day.replace(day=monthrange(day.year, day.month)[1])


def date_after_months(day: date, months: int) -> str:
    year, month = divmod(day.year * 12 + day.month - 1 + months, 12)
    month += 1
    day_of_month = min(day.day, monthrange(year, month)[1])
    return f"{year:04d}-{month:02d}-{day_of_month:02d}"


def valid_uint(value, limit=100_000_000) -> bool:
    return type(value) is int and 0 <= value <= limit


def validate(plan: dict, allowed: set[str]) -> dict:
    goal = plan.get("goal")
    if goal is not None:
        if (not isinstance(goal, dict) or not valid_uint(goal.get("target")) or not goal["target"]
                or not valid_uint(goal.get("saved")) or not valid_uint(goal.get("months"), 600) or not goal["months"]):
            raise ActionError("請填寫有效的目標金額、已存金額及期限（月）")
        goal = {key: goal[key] for key in ("target", "saved", "months")}
    cuts = plan.get("reductions", {})
    if not isinstance(cuts, dict) or not all(key in allowed and valid_uint(value) for key, value in cuts.items()):
        raise ActionError("請選擇可調整項目並輸入非負的削減金額")
    return {"goal": goal, "reductions": cuts, "include_one_off": plan.get("include_one_off") is True}


def goal_result(goal: dict | None, net: float, as_of: str, loan: dict | None = None) -> dict | None:
    if goal is None:
        return None
    left = Decimal(max(0, goal["target"] - goal["saved"]))
    anchor = date.fromisoformat(as_of)
    monthly = Decimal(str(net))
    payment = Decimal(str(loan["monthly_payment"])) if loan else Decimal(0)
    available = monthly - payment
    required = (left / goal["months"]).quantize(Decimal("0.01"), rounding=ROUND_CEILING)
    months = 0 if not left else None
    if left and available >= 0 and monthly > 0:
        if not loan:
            months = int((left / monthly).to_integral_value(rounding=ROUND_CEILING))
        else:
            regular_months = loan["months"] - 1
            if available > 0 and left <= available * regular_months:
                months = int((left / available).to_integral_value(rounding=ROUND_CEILING))
            else:
                last = max(Decimal(0), monthly - Decimal(str(loan["final_payment"])))
                residual = max(Decimal(0), left - available * regular_months - last)
                months = loan["months"] + int((residual / monthly).to_integral_value(rounding=ROUND_CEILING))
    return {"remaining": float(left), "required_monthly": float(required),
            "available_monthly": money(available), "monthly_gap": money(max(0, required - max(available, 0))),
            "deadline": date_after_months(anchor, goal["months"]),
            "months": months, "eta": date_after_months(anchor, months) if months is not None else None}


def bucket(row: dict) -> tuple[str, str, str]:
    if row.get("subscription"):
        return f"subscription:{row['id']}", row["category"], row["name"]
    if row.get("group"):
        return f"group:{row['group']}", row["category"], row["group"]
    return f"category:{row['category']}", row["category"], row["category"]


def forecast(rows: list[dict], period: dict, plan: dict) -> tuple[dict, list[dict], dict]:
    end = date.fromisoformat(period["end"])
    last_day = month_end(end)
    month_period = period | {"start": end.replace(day=1).isoformat()}
    incurred = ledger.select(rows, month_period)
    sample = ledger.select(rows, period)
    remaining_days = (last_day - end).days
    sample_days = (end - date.fromisoformat(period["start"])).days + 1
    variable = [t for t in sample if t["spending"] and not t["series"]
                and (not t["one_off"] or plan["include_one_off"])]
    daily_total = sum(t["spending"] for t in variable)
    future_variable = money(Decimal(daily_total) * remaining_days / sample_days)

    sums = ledger.totals(incurred, month_period)
    series = ledger.recurring(rows, period)
    current_month = end.strftime("%Y-%m")
    unpaid = []
    expected_income = sums["income"]
    posted_series = {(t["account_id"], t["series"]) for t in incurred if t["series"]}
    for charge in series:
        if not charge["known"]:
            continue
        original = charge["transactions"][0]
        if (original["account_id"], original["series"]) in posted_series:
            continue
        # 同一月份入帳一次。上期金額及日別用於模擬尚未扣款。
        due = end.replace(day=min(last_day.day, int(original["date"][8:]))).isoformat()
        if charge["kind"] == "salary":
            expected_income += charge["monthly_amount"]
        else:
            unpaid.append({"id": charge["id"], "name": charge["name"], "amount": charge["monthly_amount"],
                           "due": due, "last_date": charge["last_date"], "category": charge["category"],
                           "kind": charge["kind"], "subscription": charge["subscription"]})
    pending_amount = sum(t["amount"] for t in unpaid)
    projected = money(sums["spending"] + pending_amount + future_variable)

    pools: dict[tuple, Decimal] = defaultdict(Decimal)
    for row in incurred:
        if row["spending"] and row["kind"] != "loan" and not row["one_off"]:
            key = row | {"id": f"{row['account_id']}/{row['series']}", "name": row["merchant"]}
            pools[bucket(key)] += row["spending"]
    for charge in unpaid:
        if charge["kind"] != "loan":
            pools[bucket(charge)] += charge["amount"]
    for row in variable:
        if not row["one_off"]:
            pools[bucket(row)] += Decimal(row["spending"]) * remaining_days / sample_days

    result = {
        "month": current_month, "period_start": month_period["start"], "month_end": last_day.isoformat(),
        "incurred": sums["spending"], "unpaid_fixed": pending_amount, "unpaid": unpaid,
        "remaining_variable": future_variable, "spending": projected, "income": expected_income,
        "net": money(expected_income - projected), "sample_days": sample_days, "remaining_days": remaining_days,
        "daily_spending": daily_total, "daily_average": money(Decimal(daily_total) / sample_days),
        "one_off": sum(t["spending"] for t in incurred if t["one_off"]),
    }
    return result, sample, pools


def savings(pools: dict, reductions: dict[str, int]) -> tuple[list[dict], list[dict], float]:
    options = {}
    by_category: dict[str, Decimal] = defaultdict(Decimal)
    for (key, category, label), amount in pools.items():
        if category == "待分類":
            continue
        by_category[category] += amount
        if not key.startswith("category:"):
            option = options.setdefault(key, {"id": key, "name": label, "kind": "訂閱" if key.startswith("subscription:") else "支出項目",
                                               "cap": Decimal(0), "categories": defaultdict(Decimal)})
            option["cap"] += amount
            option["categories"][category] += amount
    for category in ledger.CATEGORIES[:-1]:
        key = f"category:{category}"
        options[key] = {"id": key, "name": category, "kind": "消費類別", "cap": by_category[category],
                        "categories": {category: by_category[category]}}

    used = []
    saved = Decimal(0)
    for option in options.values():
        key = option["id"]
        requested = reductions.get(key)
        allowance = sum(min(cap, by_category[category]) for category, cap in option["categories"].items())
        left = min(Decimal(requested or 0), allowance)
        cut = left
        for category, cap in option["categories"].items():
            applied = min(left, cap, by_category[category])
            by_category[category] -= applied
            left -= applied
        saved += cut
        if requested is not None:
            used.append({"id": key, "requested": requested, "applied": money(cut)})
    return [{k: money(v) if k == "cap" else v for k, v in item.items() if k != "categories"} for item in options.values()], used, money(saved)


def monthly_basis(rows: list[dict], scope: dict) -> dict | None:
    end = date.fromisoformat(scope["end"])
    last = end if end == month_end(end) else end.replace(day=1) - timedelta(days=1)
    first = last.replace(day=1).isoformat()
    if first < ledger.demo().metadata["period_start"]:
        return None
    period = scope | {"start": first, "end": last.isoformat()}
    return {"scope": period, "account": ledger.account_label(scope["account_id"]),
            "source": ledger.demo().metadata["source"], **ledger.totals(ledger.select(rows, period), period)}


def report(period: dict, overrides: dict, plan: dict) -> dict:
    rows = ledger.transactions(overrides)
    estimate, sample, pools = forecast(rows, period, plan)
    options, applied, reduction = savings(pools, plan["reductions"])
    adjusted = money(estimate["net"] + reduction)
    return {"scope": period, "account": ledger.account_label(period["account_id"]), "forecast": estimate,
            "actual": monthly_basis(rows, period), "categories": ledger.categories(sample),
            "one_off_transactions": [t for t in sample if t["one_off"]], "options": options,
            "plan": plan, "savings": {"amount": reduction, "applied": applied,
                                        "spending": money(estimate["spending"] - reduction), "net": adjusted},
            "goals": {"current": goal_result(plan["goal"], estimate["net"], period["end"]),
                      "adjusted": goal_result(plan["goal"], adjusted, period["end"])}}
