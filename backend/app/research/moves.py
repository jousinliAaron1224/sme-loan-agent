"""異常變動偵測（F-163，工具 detect_moves）：純程式。

- 單一指數：z＝(本月報酬 − 過去 lookback 個月平均) ÷ 過去 lookback 個月標準差（不含本月；ddof 見 policy），
  |z| ≥ move_sigma 列為顯著變動（工程預設 2σ、60 個月、母體標準差）。貨幣市場序列（move_exclude_series）不列。
- 組合訊號（combo_signals，工程預設清單）：all_below＝清單裡每條本月報酬都 ≤ 門檻；abs_at_least＝|本月報酬| ≥ 門檻。
- 顯著變動依 |z| 由大到小編號 MV-01、MV-02…，組合訊號接在後面。
"""
from __future__ import annotations

import math

from ..wealth.analytics import rnd
from .snapshot import SERIES_NAME, all_series, fact_id, month_index
from .store import ResearchStore, get_store
from .types import Fact, Move


def _std(xs: list[float], ddof: int) -> float:
    n = len(xs)
    if n - ddof <= 0:
        return 0.0
    mean = sum(xs) / n
    return math.sqrt(sum((x - mean) ** 2 for x in xs) / (n - ddof))


def zscore_moves(series: dict[str, list[float]], i: int, sigma: float = 2, lookback: int = 60, ddof: int = 0,
                 exclude: tuple[str, ...] | list[str] = (), names: dict[str, str] | None = None) -> tuple[list[dict], list[dict]]:
    """回 (checked, triggered)；每筆 {series_id, name, return_1m, mean, std, z, triggered}。

    第 i 個月是「本月」，用 i−lookback～i−1 算平均與標準差；歷史不足 lookback 個月就用有的部分（至少 2 筆）。
    """
    names = names or {}
    checked = []
    for sid, rs in series.items():
        if sid in exclude:
            continue
        hist = rs[max(0, i - lookback):i]
        if len(hist) < 2:
            continue
        mean = sum(hist) / len(hist)
        sd = _std(hist, ddof)
        z = (rs[i] - mean) / sd if sd > 0 else 0.0
        checked.append({"series_id": sid, "name": names.get(sid, sid), "return_1m": rnd(rs[i]), "mean": rnd(mean),
                        "std": rnd(sd), "z": rnd(z, 4), "triggered": abs(z) >= sigma})
    triggered = sorted((c for c in checked if c["triggered"]), key=lambda c: -abs(c["z"]))
    return checked, triggered


def combo_signals(latest: dict[str, float], signals: list[dict]) -> list[dict]:
    """回觸發的組合訊號 [{signal_id, name, series, threshold, returns, direction}]。"""
    out = []
    for sig in signals or []:
        sids = list(sig.get("series") or [])
        if not sids or any(s not in latest for s in sids):
            continue
        rets = {s: latest[s] for s in sids}
        th = float(sig.get("threshold", 0))
        rule = sig.get("rule")
        if rule == "all_below":
            hit = all(r <= th for r in rets.values())
        elif rule == "abs_at_least":
            hit = all(abs(r) >= abs(th) for r in rets.values())
        else:
            continue
        if hit:
            ups = sum(1 for r in rets.values() if r > 0)
            direction = "up" if ups == len(rets) else "down" if ups == 0 else "mixed"
            out.append({"signal_id": sig.get("signal_id"), "name": sig.get("name"), "series": sids, "threshold": th,
                        "returns": {s: rnd(r) for s, r in rets.items()}, "direction": direction})
    return out


def _pct(x: float) -> str:
    return f"{'+' if x >= 0 else '−'}{abs(x) * 100:.2f}%"


def detect_moves(as_of: str | None = None, store: ResearchStore | None = None) -> dict:
    """回 {"as_of", "threshold_sigma", "lookback_months", "ddof", "moves": [Move.public()], "checked": [...],
    "combos_checked": [signal_id...], "facts": [Fact.public()]}。"""
    store = store or get_store()
    policy = store.policy
    as_of = as_of or store.as_of
    months = store.wealth.months
    i = month_index(months, as_of)
    series = all_series(store)
    sigma = float(policy.get("move_sigma", 2))
    lookback = int(policy.get("lookback_months", 60))
    ddof = int(policy.get("std_ddof", 0))
    checked, triggered = zscore_moves(series, i, sigma, lookback, ddof, policy.get("move_exclude_series") or [],
                                      SERIES_NAME)
    moves: list[Move] = []
    for c in triggered:
        z = c["z"]
        moves.append(Move(move_id=f"MV-{len(moves) + 1:02d}", kind="sigma",
                          label=f"{c['name']} {_pct(c['return_1m'])}（{'+' if z >= 0 else '−'}{abs(z):.2f}σ）",
                          series_ids=[c["series_id"]], direction="up" if c["return_1m"] >= 0 else "down",
                          return_1m=c["return_1m"], z=z, mean=c["mean"], std=c["std"], threshold=sigma,
                          fact_ids=[fact_id(c["series_id"], "1M")]))
    latest = {sid: rs[i] for sid, rs in series.items()}
    for sig in combo_signals(latest, policy.get("combo_signals") or []):
        moves.append(Move(move_id=f"MV-{len(moves) + 1:02d}", kind="combo", label=str(sig["name"]),
                          series_ids=sig["series"], direction=sig["direction"], threshold=sig["threshold"],
                          signal_id=sig["signal_id"], returns=sig["returns"],
                          fact_ids=[fact_id(s, "1M") for s in sig["series"]]))
    facts = [Fact(fact_id=m.move_id, kind="move", label=m.label,
                  value={"return_1m": m.return_1m, "z": m.z, "mean": m.mean, "std": m.std, "returns": m.returns},
                  unit="sigma" if m.kind == "sigma" else "pct", as_of=as_of, source="detect_moves",
                  method=(f"本月報酬偏離過去 {lookback} 個月平均 ≥ {sigma:g} 個標準差" if m.kind == "sigma"
                          else f"組合訊號 {m.signal_id}"), series_id=m.series_ids[0] if m.series_ids else None)
             for m in moves]
    return {"as_of": as_of, "period": months[i], "threshold_sigma": sigma, "lookback_months": lookback, "ddof": ddof,
            "moves": [m.public() for m in moves], "checked": checked,
            "combos_checked": [s.get("signal_id") for s in policy.get("combo_signals") or []],
            "facts": [f.public() for f in facts]}


def moves_from_result(result: dict) -> list[Move]:
    return [Move(**m) for m in result["moves"]]
