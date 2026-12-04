"""目標試算（F-22 plan_goal）：月複利、每月月底投入／提領。

- 月利率 i＝(1+年報酬)^(1/12)−1（跟 analytics 的幾何年化一致）
- 終值＝現有資產×(1+i)^n＋每月投入×((1+i)^n−1)/i（i=0 時＝每月投入×n）
- 需要的每月投入＝(目標−現有資產終值)/年金終值係數
- 需要的年報酬：二分法（找得到就回傳；做不到回 None；已經足夠回 0）
- 提領型：每月先計息再提領，回「可撐幾年」＝餘額歸零前能足額提領的月數÷12
"""
from __future__ import annotations

import math

from .store import WealthError

WITHDRAWAL_TYPES = {"retirement_income"}
GOAL_TYPES = {"retirement_income", "education", "growth", "regular_saving"}
RETURN_SEARCH_LOW = 0.0      # 二分法下限：不考慮負報酬
RETURN_SEARCH_HIGH = 1.0     # 二分法上限：年報酬 100%，再高就當做不到
MAX_MONTHS = 1200            # 提領試算上限 100 年；超過視為「可長期支應」
EPS = 1e-9


def monthly_rate(annual_return: float) -> float:
    if annual_return <= -1:
        raise WealthError("年報酬不能小於或等於 −100%")
    return (1 + annual_return) ** (1 / 12) - 1


def future_value(present: float, monthly: float, months: int, i: float) -> float:
    growth = (1 + i) ** months
    annuity = months if abs(i) < EPS else (growth - 1) / i
    return present * growth + monthly * annuity


def annuity_factor(months: int, i: float) -> float:
    return float(months) if abs(i) < EPS else ((1 + i) ** months - 1) / i


def present_value_of_withdrawals(withdrawal: float, months: int, i: float) -> float:
    """每月月底提領 withdrawal、共 months 個月，期初需要的本金。"""
    if abs(i) < EPS:
        return withdrawal * months
    return withdrawal * (1 - (1 + i) ** -months) / i


def months_sustainable(present: float, withdrawal: float, i: float) -> int | None:
    """能足額提領幾個月；None＝報酬足以長期支應（或超過 100 年）。"""
    if withdrawal <= 0:
        return None
    if present <= 0:
        return 0
    if abs(i) < EPS:
        return int(math.floor(present / withdrawal + EPS))
    if present * i >= withdrawal - EPS:
        return None
    # B_n = P(1+i)^n − W((1+i)^n−1)/i ≥ 0 ⇔ (1+i)^n ≤ W/(W−P·i)
    n = math.log(withdrawal / (withdrawal - present * i)) / math.log(1 + i)
    n = int(math.floor(n + EPS))
    return None if n > MAX_MONTHS else n


def _bisect(fn, target: float, lo: float = RETURN_SEARCH_LOW, hi: float = RETURN_SEARCH_HIGH) -> float | None:
    """找最小的年報酬 r 使 fn(r) ≥ target（fn 單調遞增）。"""
    if fn(lo) >= target - 1e-6:
        return 0.0
    if fn(hi) < target:
        return None
    for _ in range(200):
        mid = (lo + hi) / 2
        if fn(mid) >= target:
            hi = mid
        else:
            lo = mid
    return hi


def _round(x: float | None, nd: int = 0):
    if x is None:
        return None
    return int(round(x)) if nd == 0 else round(x, nd)


def plan_goal(goal_type: str, target_amount: float = 0, years: float = 0, current_amount: float = 0,
              monthly_contribution: float = 0, assumed_return: float = 0.0, monthly_withdrawal: float = 0) -> dict:
    if goal_type not in GOAL_TYPES:
        raise WealthError(f"不認得的目標類型 {goal_type}（可用：{'、'.join(sorted(GOAL_TYPES))}）")
    for name, v in (("target_amount", target_amount), ("years", years), ("current_amount", current_amount),
                    ("monthly_contribution", monthly_contribution), ("monthly_withdrawal", monthly_withdrawal)):
        if v is None or v < 0:
            raise WealthError(f"{name} 不能是負數或空值")
    i = monthly_rate(assumed_return)
    n = int(round(years * 12))
    result: dict = {
        "goal_type": goal_type,
        "inputs": {"target_amount": target_amount, "years": years, "current_amount": current_amount,
                   "monthly_contribution": monthly_contribution, "monthly_withdrawal": monthly_withdrawal,
                   "assumed_return": assumed_return},
        "assumptions": {
            "assumed_annual_return": assumed_return,
            "monthly_rate": round(i, 8),
            "months": n,
            "compounding": "月複利，月利率＝(1+年報酬)^(1/12)−1",
            "timing": "每月月底投入或提領",
            "not_included": "未計通膨、稅負、費用與報酬波動；假設報酬不代表未來績效",
        },
    }

    if goal_type in WITHDRAWAL_TYPES or monthly_withdrawal > 0:
        w = monthly_withdrawal
        if w <= 0:
            raise WealthError("提領型目標需要 monthly_withdrawal（每月提領金額）")
        m = months_sustainable(current_amount, w, i)
        need = present_value_of_withdrawals(w, n, i) if n else 0.0
        gap = need - current_amount
        req_return = None
        if n:
            req_return = _bisect(lambda r: current_amount - present_value_of_withdrawals(w, n, monthly_rate(r)), 0.0)
        result.update({
            "mode": "withdrawal",
            "monthly_withdrawal": w,
            "months_sustainable": m,
            "years_sustainable": None if m is None else round(m / 12, 1),
            "sustainable_indefinitely": m is None,
            "required_principal": _round(need),
            "gap": _round(max(0.0, gap)),
            "surplus": _round(max(0.0, -gap)),
            "sufficient": gap <= 1e-6,
            "required_annual_return": None if req_return is None else round(req_return, 6),
            "total_withdrawal": _round(w * n),
        })
        return result

    projected = future_value(current_amount, monthly_contribution, n, i)
    contributed = current_amount + monthly_contribution * n
    result.update({
        "mode": "accumulation",
        "projected_value": _round(projected),
        "total_contribution": _round(contributed),
        "projected_gain": _round(projected - contributed),
    })
    if target_amount > 0:
        gap = target_amount - projected
        fv_current = current_amount * (1 + i) ** n
        factor = annuity_factor(n, i)
        req_monthly = max(0.0, target_amount - fv_current) / factor if factor > 0 else None
        req_return = None
        if n:
            req_return = _bisect(lambda r: future_value(current_amount, monthly_contribution, n, monthly_rate(r)),
                                 target_amount)
        result.update({
            "target_amount": target_amount,
            "gap": _round(max(0.0, gap)),
            "surplus": _round(max(0.0, -gap)),
            "sufficient": gap <= 1e-6,
            "required_monthly_contribution": _round(req_monthly) if req_monthly is not None else None,
            "required_annual_return": None if req_return is None else round(req_return, 6),
        })
    return result
