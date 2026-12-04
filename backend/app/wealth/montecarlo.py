"""目標蒙地卡羅（F-29）：用方案的歷史組合月報酬重抽樣（bootstrap），算達成目標的機率與期末金額百分位。

工程預設（README 11 節）：固定種子、1,000 次；每月先計報酬、再投入或提領（與 planning.py 的確定性試算一致）。
資料是模擬的歷史月報酬，不是真實市場；結果是情境分布，不是保證。純 Python，不呼叫模型。
"""
from __future__ import annotations

import random
from typing import Mapping

from .analytics import portfolio_returns
from .store import WealthError, WealthStore

RUNS = 1000
SEED = 20261204


def _pctl(sorted_values: list[float], q: float) -> int:
    return int(round(sorted_values[int(round(q * (len(sorted_values) - 1)))]))


def simulate(monthly_returns: list[float], months: int, current_amount: float, monthly_contribution: float = 0,
             monthly_withdrawal: float = 0, target_amount: float = 0, runs: int = RUNS, seed: int = SEED) -> dict:
    if not monthly_returns:
        raise WealthError("沒有歷史月報酬，不能做蒙地卡羅")
    if months <= 0:
        raise WealthError("蒙地卡羅需要大於 0 的年限")
    rng = random.Random(seed)
    withdrawing = monthly_withdrawal > 0
    ends: list[float] = []
    depleted: list[int] = []
    for _ in range(runs):
        value = float(current_amount)
        for t in range(months):
            value = value * (1 + rng.choice(monthly_returns)) + monthly_contribution - monthly_withdrawal
            if value <= 0:
                value = 0.0
                depleted.append(t + 1)
                break
        ends.append(value)
    ends.sort()
    if withdrawing:
        success = (runs - len(depleted)) / runs
        criterion = f"{months} 個月內每月提領 NT${monthly_withdrawal:,.0f} 都沒有用完"
    elif target_amount > 0:
        success = sum(1 for v in ends if v >= target_amount) / runs
        criterion = f"期末金額達到目標 NT${target_amount:,.0f}"
    else:
        success = None
        criterion = "沒有目標金額，只看期末分布"
    depleted.sort()
    return {
        "method": "monte_carlo", "runs": runs, "seed": seed, "months": months,
        "sample_months": len(monthly_returns),
        "success_probability": round(success, 4) if success is not None else None,
        "success_criterion": criterion,
        "end_value_p10": _pctl(ends, 0.10), "end_value_p50": _pctl(ends, 0.50), "end_value_p90": _pctl(ends, 0.90),
        "depleted_runs": len(depleted),
        "median_depletion_month": depleted[len(depleted) // 2] if depleted else None,
        "assumptions": "歷史月報酬（模擬資料）重抽樣、每月先計報酬再投入或提領；未計通膨、稅負；結果是情境分布，不是保證",
    }


def monte_carlo_goal(store: WealthStore, weights: Mapping[str, float], years: float, current_amount: float,
                     monthly_contribution: float = 0, monthly_withdrawal: float = 0, target_amount: float = 0,
                     runs: int = RUNS, seed: int = SEED) -> dict:
    total = sum(weights.values())
    if total <= 0:
        raise WealthError("方案沒有權重")
    norm = {k: v / total for k, v in weights.items()}
    result = simulate(portfolio_returns(norm, store), int(round(years * 12)), current_amount, monthly_contribution,
                      monthly_withdrawal, target_amount, runs, seed)
    result["sample_period"] = f"{store.months[0]}～{store.months[-1]}" if store.months else ""
    return result
