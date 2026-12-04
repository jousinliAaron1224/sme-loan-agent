"""往來實績（F-57）：本行帳戶每月入出帳、日均餘額、既有貸款。

- months：最近 12 個月（as_of 往回，含 as_of 當月）
- inflow_2024／inflow_2025：整年入帳合計；inflow_growth_2025＝2025／2024－1
- avg_daily_balance_3m：最近 3 個月日均餘額的平均；avg_daily_balance_prev_9m：再往前 9 個月的平均（X-07 用）
- balance_drop_months：最近 12 個月裡，月底餘額比上個月掉超過 20% 的月份
- bank_short_term_debt：本行既有「週轉金」類貸款餘額（seed loans.json；營運週轉金試算當作短期借款）
"""
from __future__ import annotations

from .store import CreditStore

BALANCE_DROP = 0.20  # 工程預設


def _year_sum(monthly: list[dict], year: int, key: str = "inflow") -> int:
    return int(sum(m[key] for m in monthly if m["month"].startswith(f"{year}-")))


def _avg(values: list[float]) -> float | None:
    return sum(values) / len(values) if values else None


def summarize_monthly(monthly: list[dict], as_of: str) -> dict:
    ym = as_of[:7]
    upto = [m for m in monthly if m["month"] <= ym]
    last12 = upto[-12:]
    last3, prev9 = last12[-3:], last12[:-3]
    i24, i25 = _year_sum(monthly, 2024), _year_sum(monthly, 2025)
    drops = []
    for i in range(1, len(last12)):
        before, now = last12[i - 1]["end_balance"], last12[i]["end_balance"]
        if before > 0 and (before - now) / before > BALANCE_DROP:
            drops.append(last12[i]["month"])
    adb3 = _avg([m["avg_daily_balance"] for m in last3])
    adb9 = _avg([m["avg_daily_balance"] for m in prev9])
    return {
        "months": last12,
        "inflow_2024": i24, "inflow_2025": i25,
        "inflow_growth_2025": round(i25 / i24 - 1, 4) if i24 else None,
        "avg_inflow_12m": int(round(_avg([m["inflow"] for m in last12]) or 0)),
        "avg_daily_balance_3m": None if adb3 is None else int(round(adb3)),
        "avg_daily_balance_prev_9m": None if adb9 is None else int(round(adb9)),
        "last3_months": [m["month"] for m in last3], "prev9_months": [m["month"] for m in prev9],
        "balance_drop_months": drops,
    }


def analyze_bank_relationship(store: CreditStore, case_id: str) -> dict:
    case = store.case(case_id)
    cid = case["customer_id"]
    loans = [{"loan_id": ln["loan_id"], "type": ln["type"], "outstanding": int(ln["outstanding"]),
              "status": ln.get("status"), "monthly_payment": int(ln.get("monthly_payment") or 0)}
             for ln in store.bank_loans(cid)]
    return {
        "case_id": case_id, "customer_id": cid,
        **summarize_monthly(store.monthly(cid), store.as_of),
        "loans": loans,
        "bank_loans_total": sum(ln["outstanding"] for ln in loans),
        "bank_short_term_debt": sum(ln["outstanding"] for ln in loans if "週轉金" in (ln["type"] or "")),
    }
