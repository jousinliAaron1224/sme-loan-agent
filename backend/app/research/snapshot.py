"""市場快照（F-162，工具 get_market_snapshot）：純程式，沿用 wealth/analytics.py 的 performance()。

13 條指數＋美元兌新台幣，基準月（as_of 的年月）的：
1M／3M／YTD／1Y 報酬（月報酬連乘）、1 年年化波動（近 12 個月樣本標準差 ×√12）、
1 年最大回撤（近 12 個月淨值自前高的最大跌幅）、本月排名（1M 報酬由高到低，1＝最好）。
每個數字都有事實 ID：D-<序列>-<1M|3M|YTD|1Y|VOL|MDD|RANK>。
"""
from __future__ import annotations

import math

from ..wealth.analytics import performance, rnd
from ..wealth.stress import run_stress_test
from .store import MARKET_SOURCE, ResearchError, ResearchStore, get_store
from .types import Fact

# (序列 ID, 名稱, 類別)；USDTWD 正值＝美元升值、新台幣貶值
SERIES_META: list[tuple[str, str, str]] = [
    ("TWD_MM", "示範台幣貨幣市場指數", "貨幣"),
    ("USD_MM", "示範美元貨幣市場指數", "貨幣"),
    ("GL_GOV", "示範全球公債指數", "債券"),
    ("GL_IG", "示範全球投資等級債指數", "債券"),
    ("GL_HY", "示範全球非投資等級債指數", "債券"),
    ("EM_BOND", "示範新興市場債指數", "債券"),
    ("GL_EQ", "示範全球股票指數", "股票"),
    ("US_EQ", "示範美國股票指數", "股票"),
    ("TW_EQ", "示範台灣股票指數", "股票"),
    ("EM_SINGLE", "示範新興市場股票指數", "股票"),
    ("TECH", "示範全球科技股指數", "股票"),
    ("GOLD", "示範黃金指數", "商品"),
    ("MULTI", "示範多重資產指數", "多重資產"),
    ("USDTWD", "美元兌新台幣", "匯率"),
]
SERIES_NAME = {s: n for s, n, _ in SERIES_META}
METRICS = ("1M", "3M", "YTD", "1Y", "VOL", "MDD", "RANK")
METRIC_LABEL = {"1M": "1 個月報酬", "3M": "3 個月報酬", "YTD": "年初至今報酬", "1Y": "1 年報酬",
                "VOL": "1 年年化波動", "MDD": "1 年最大回撤", "RANK": "本月報酬排名"}
METRIC_METHOD = {"1M": "基準月月報酬", "3M": "近 3 個月月報酬連乘 −1", "YTD": "當年 1 月起月報酬連乘 −1",
                 "1Y": "近 12 個月月報酬連乘 −1", "VOL": "近 12 個月月報酬樣本標準差 ×√12",
                 "MDD": "近 12 個月淨值自前高的最大跌幅", "RANK": "14 條序列 1 個月報酬由高到低排名"}
ROW_KEYS = {"1M": "return_1m", "3M": "return_3m", "YTD": "return_ytd", "1Y": "return_1y",
            "VOL": "vol_1y", "MDD": "mdd_1y", "RANK": "rank_1m"}


def fact_id(series_id: str, metric: str) -> str:
    return f"D-{series_id}-{metric}"


def all_series(store: ResearchStore | None = None) -> dict[str, list[float]]:
    w = (store or get_store()).wealth
    out = {sid: list(v) for sid, v in w.index_series.items()}
    out.update({sid: list(v) for sid, v in w.fx_series.items()})
    return out


def month_index(months: list[str], as_of: str) -> int:
    ym = str(as_of)[:7]
    if ym not in months:
        raise ResearchError(f"市場資料沒有 {ym} 的月報酬（資料到 {months[-1]}）")
    return months.index(ym)


def cumulative(rs: list[float]) -> float:
    return math.prod(1 + r for r in rs) - 1


def series_row(sid: str, rs: list[float], months: list[str], i: int) -> dict:
    """單一序列在第 i 個月（含）的各項指標（不含排名）。"""
    ytd_start = next(k for k in range(i + 1) if months[k][:4] == months[i][:4])
    last12 = rs[max(0, i - 11):i + 1]
    perf = performance(last12)
    return {
        "series_id": sid, "name": SERIES_NAME.get(sid, sid),
        "group": next((g for s, _, g in SERIES_META if s == sid), ""),
        "return_1m": rnd(rs[i]),
        "return_3m": rnd(cumulative(rs[max(0, i - 2):i + 1])),
        "return_ytd": rnd(cumulative(rs[ytd_start:i + 1])),
        "return_1y": rnd(cumulative(last12)),
        "vol_1y": perf["annual_volatility"],
        "mdd_1y": perf["max_drawdown"],
    }


def get_market_snapshot(as_of: str | None = None, store: ResearchStore | None = None) -> dict:
    """回 {"as_of", "period", "source", "series_count", "rows": [...], "facts": [Fact.public()...], "method"}。

    rows 每列：series_id、name、group、return_1m、return_3m、return_ytd、return_1y、vol_1y、mdd_1y、rank_1m、
    fact_ids（{"1M": "D-GL_IG-1M", ...}）。報酬是小數（0.0333＝3.33%）。
    """
    store = store or get_store()
    as_of = as_of or store.as_of
    months = store.wealth.months
    i = month_index(months, as_of)
    series = all_series(store)
    order = [s for s, _, _ in SERIES_META if s in series]
    rows = [series_row(sid, series[sid], months, i) for sid in order]
    ranked = sorted(rows, key=lambda r: -r["return_1m"])
    for rank, row in enumerate(ranked, start=1):
        row["rank_1m"] = rank
    facts: list[Fact] = []
    for row in rows:
        row["fact_ids"] = {m: fact_id(row["series_id"], m) for m in METRICS}
        for m in METRICS:
            facts.append(Fact(fact_id=fact_id(row["series_id"], m), kind="market",
                              label=f"{row['name']} {METRIC_LABEL[m]}", value=row[ROW_KEYS[m]],
                              unit="rank" if m == "RANK" else "pct", as_of=as_of, source=MARKET_SOURCE,
                              method=METRIC_METHOD[m], series_id=row["series_id"]))
    return {
        "as_of": as_of, "period": months[i], "source": MARKET_SOURCE, "series_count": len(rows),
        "note": "模擬資料，不代表真實市場",
        "method": {m: METRIC_METHOD[m] for m in METRICS},
        "rows": rows, "facts": [f.public() for f in facts],
    }


def snapshot_facts(snapshot: dict) -> list[Fact]:
    return [Fact(**f) for f in snapshot["facts"]]


def risk_scenarios(store: ResearchStore | None = None, as_of: str | None = None) -> dict:
    """第 6 段風險情境：用 policy 的示範標準組合跑 B 的 run_stress_test；每個情境一個事實 ST-<情境 ID>。"""
    store = store or get_store()
    as_of = as_of or store.as_of
    sp = store.policy.get("standard_portfolio") or {}
    result = run_stress_test(store.wealth, dict(sp.get("weights") or {}), float(sp.get("amount") or 1_000_000))
    facts = []
    for sc in result["scenarios"]:
        value = {"loss_pct": sc.get("loss_pct"), "loss_twd": sc.get("loss_twd"), "worst_value": sc.get("worst_value")}
        facts.append(Fact(fact_id=f"ST-{sc['id']}", kind="stress", label=f"{sp.get('name', '標準組合')}：{sc.get('name')}",
                          value=value, unit="pct", as_of=as_of, source="run_stress_test",
                          method="B 的壓力測試（歷史情境回放、假設情境衝擊）"))
    return {"as_of": as_of, "portfolio": {"name": sp.get("name"), "amount": result["amount"], "weights": result["weights"]},
            "scenarios": [{"fact_id": f"ST-{sc['id']}", "id": sc["id"], "name": sc.get("name"), "type": sc.get("type"),
                           "loss_pct": sc.get("loss_pct"), "loss_twd": sc.get("loss_twd"),
                           "worst_value": sc.get("worst_value")} for sc in result["scenarios"]],
            "worst_scenario_id": result["worst_scenario_id"], "disclaimer": result["disclaimer"],
            "facts": [f.public() for f in facts]}
