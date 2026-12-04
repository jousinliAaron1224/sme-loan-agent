"""資金需求試算（營運週期法，KB-CR-06）。有 X-01／X-02 差異時，營收改用 401。"""
from __future__ import annotations

from .crossval import vat_annual
from .financials import days
from .guarantee import monthly_payment


def compute(fin: list[dict], vat: list[dict], crossval: dict, short_bank: int, short_other: int, other_total: int,
            case: dict, policy: dict) -> dict:
    cur, prev = fin[-1], fin[-2]
    y, req = cur["year"], int(case["requested_amount"])
    va = vat_annual(vat)
    use_vat = any(f["id"] in ("X-01", "X-02") for f in crossval["findings"]) and bool(va.get(y))
    base = va[y] if use_vat else cur["revenue"]
    base_prev = va.get(y - 1) if use_vat else prev["revenue"]
    growth = base / base_prev - 1 if base_prev else 0.0
    forecast = round(base * (1 + min(growth, policy["growth_cap"])))
    dso, dio, dpo = days(cur)
    cycle = max(0.0, (dso or 0) + (dio or 0) - (dpo or 0))
    wc_need = round(forecast / 365 * cycle)
    short = short_bank + short_other
    safe = round((cur["cogs"] + cur["opex"]) / 12 * policy["safe_cash_months"])
    excess = max(0, cur["cash"] - safe)
    cap = max(0, wc_need - short - excess)
    dscr = None
    if case["facility_type"] != "working_capital":
        service = monthly_payment(req, policy["dscr_rate_assumption"] * 100, int(case["tenor_months"])) * 12
        dscr = round((cur["net_income"] + cur["depreciation"] + cur["interest_expense"]) / service, 2) if service else None
    total = short_bank + other_total + req
    return {"basis": "401 銷售額" if use_vat else "財報營收", "base_revenue": base, "growth": round(growth, 4),
            "forecast": forecast, "cycle_days": round(cycle, 1), "dso": round(dso or 0, 1), "dio": round(dio or 0, 1),
            "dpo": round(dpo or 0, 1), "wc_need": wc_need, "short_debt": short, "safe_cash": safe, "excess_cash": excess,
            "wc_cap": cap, "requested": req, "request_to_cap": round(req / cap, 4) if cap else None,
            "loan_to_revenue": round(total / cur["revenue"], 4), "dscr": dscr, "total_credit": short_bank + req,
            "is_wc": case["facility_type"] == "working_capital"}
