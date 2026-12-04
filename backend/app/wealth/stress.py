"""情境與壓力測試（F-22 run_stress_test）：以 amount（預設 100 萬）為本金。

- 歷史情境：用情境期間內的組合月報酬（每月再平衡）走一遍，回報最低點剩多少、跌幅、期末值；
  回到原點月數＝從情境第一個月起算，跌到低點後第一次回到本金的月數（之後資料不夠就 None）。
- 假設情境：每檔商品的衝擊＝shocks[index_id]；美元商品再乘 (1+fx_shock)。
  結構型商品（到期保本）與存款不受衝擊（計畫 2.5），提前贖回損失另列在 notes。
"""
from __future__ import annotations

from typing import Any

from .allocation import normalize_weights
from .analytics import check_weights, item_returns, rnd
from .store import DEPOSIT_ID, WealthError, WealthStore

UNSHOCKED_CLASSES = {"structured", "deposit"}


def _portfolio_path(store: WealthStore, weights: dict[str, float]) -> list[float]:
    series = {pid: item_returns(store, pid) for pid in weights}
    return [sum(w * series[pid][t] for pid, w in weights.items()) for t in range(len(store.months))]


def _historical(store: WealthStore, sc: dict, weights: dict[str, float], amount: float) -> dict:
    months = store.months
    if sc["start"] not in months or sc["end"] not in months:
        raise WealthError(f"情境 {sc['id']} 的期間 {sc['start']}～{sc['end']} 不在市場資料範圍內")
    s, e = months.index(sc["start"]), months.index(sc["end"])
    path = _portfolio_path(store, weights)
    value = amount
    worst, trough_idx = amount, None
    for t in range(s, e + 1):
        value *= 1 + path[t]
        if value < worst:
            worst, trough_idx = value, t
    end_value = value
    recover = None
    if trough_idx is None:
        recover = 0  # 期間內從沒低於本金
    else:
        v = worst
        for t in range(trough_idx + 1, len(months)):
            v *= 1 + path[t]
            if v >= amount - 1e-6:
                recover = t - s + 1
                break
        else:
            recover = None
    return {
        "id": sc["id"], "name": sc.get("name"), "type": "historical", "start": sc["start"], "end": sc["end"],
        "amount": int(round(amount)), "worst_value": int(round(worst)), "loss_twd": int(round(worst - amount)),
        "loss_pct": rnd(worst / amount - 1), "end_value": int(round(end_value)),
        "end_return": rnd(end_value / amount - 1),
        "trough_month": months[trough_idx] if trough_idx is not None else None,
        "months_to_recover": recover,
    }


def _hypothetical(store: WealthStore, sc: dict, weights: dict[str, float], amount: float) -> dict:
    shocks = sc.get("shocks") or {}
    fx = float(sc.get("fx_shock") or 0)
    impacts = []
    total_shock = 0.0
    for pid, w in weights.items():
        if pid == DEPOSIT_ID:
            shock = 0.0
        else:
            p = store.product(pid)
            if p.get("asset_class") in UNSHOCKED_CLASSES:
                shock = 0.0
            else:
                shock = float(shocks.get(p.get("index_id"), 0.0))
                if p.get("currency") == "USD":
                    shock = (1 + shock) * (1 + fx) - 1
        total_shock += w * shock
        impacts.append({"product_id": pid, "weight": rnd(w), "shock": rnd(shock),
                        "loss_twd": int(round(amount * w * shock))})
    worst = amount * (1 + total_shock)
    return {
        "id": sc["id"], "name": sc.get("name"), "type": "hypothetical",
        "amount": int(round(amount)), "worst_value": int(round(worst)), "loss_twd": int(round(worst - amount)),
        "loss_pct": rnd(total_shock), "end_value": int(round(worst)), "end_return": rnd(total_shock),
        "trough_month": None, "months_to_recover": None, "items": impacts,
    }


def run_stress_test(store: WealthStore, weights: Any, amount: float = 1_000_000) -> dict:
    w, _ = normalize_weights(weights)
    check_weights(w)
    if amount is None or amount <= 0:
        raise WealthError("amount 必須大於 0")
    for pid in w:
        if pid != DEPOSIT_ID:
            store.product(pid)
    scenarios = store.scenarios
    results = [_historical(store, sc, w, amount) for sc in scenarios.get("historical", [])]
    results += [_hypothetical(store, sc, w, amount) for sc in scenarios.get("hypothetical", [])]
    notes = []
    for pid in w:
        if pid == DEPOSIT_ID:
            continue
        p = store.product(pid)
        liq = p.get("liquidity") or {}
        if p.get("asset_class") == "structured":
            notes.append({"product_id": pid, "text": "結構型商品到期保本，假設情境不計衝擊；提前贖回按淨值再扣損失",
                          "early_redemption_penalty_pct": liq.get("early_redemption_penalty_pct")})
    worst = min(results, key=lambda r: r["worst_value"]) if results else None
    return {
        "amount": int(round(amount)),
        "weights": {pid: rnd(v) for pid, v in w.items()},
        "scenarios": results,
        "worst_scenario_id": worst["id"] if worst else None,
        "worst_value": worst["worst_value"] if worst else None,
        "notes": notes,
        "disclaimer": "模擬資料與假設情境，不代表未來實際結果",
    }
