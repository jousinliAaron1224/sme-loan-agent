"""圖表規格（F-165，工具 make_chart）：純程式，只產生規格（類型、資料、標題、來源、基準日），前端用 SVG 畫。

預設樣式（preset）：
- returns      CH-RETURNS     grouped_bar：14 條序列的 1 個月與年初至今報酬
- returns_1m   CH-RETURNS-1M  bar：14 條序列的 1 個月報酬（由高到低）
- cumulative   CH-CUMULATIVE  line：近 12 個月累積報酬走勢（series_ids 可指定，預設 4 條）
- zscore       CH-ZSCORE      bar：本月報酬偏離幾個標準差（顯著變動門檻的對照）
圖表本身也是事實（chart_fact），數字可被引用、被追溯。
"""
from __future__ import annotations

from ..wealth.analytics import rnd
from .moves import detect_moves
from .snapshot import SERIES_NAME, all_series, fact_id, get_market_snapshot, month_index
from .store import MARKET_SOURCE, ResearchError, ResearchStore, get_store
from .types import ChartSpec, Fact

PRESETS = {
    "returns": "CH-RETURNS",
    "returns_1m": "CH-RETURNS-1M",
    "cumulative": "CH-CUMULATIVE",
    "zscore": "CH-ZSCORE",
}
DEFAULT_CUMULATIVE = ["GL_IG", "GL_GOV", "US_EQ", "TECH"]


def make_chart(preset: str, as_of: str | None = None, store: ResearchStore | None = None,
               series_ids: list[str] | None = None, title: str | None = None) -> ChartSpec:
    store = store or get_store()
    as_of = as_of or store.as_of
    if preset not in PRESETS:
        raise ResearchError(f"不支援的圖表樣式 {preset}，可用：{'、'.join(PRESETS)}")
    chart_id = PRESETS[preset]
    period = as_of[:7]

    if preset in ("returns", "returns_1m"):
        snap = get_market_snapshot(as_of, store)
        rows = [r for r in snap["rows"] if not series_ids or r["series_id"] in series_ids]
        if preset == "returns_1m":
            rows = sorted(rows, key=lambda r: -r["return_1m"])
            series = [{"key": "1M", "name": "1 個月", "values": [r["return_1m"] for r in rows]}]
            fids = [fact_id(r["series_id"], "1M") for r in rows]
            default_title = f"{period} 各市場 1 個月報酬"
        else:
            series = [{"key": "1M", "name": "1 個月", "values": [r["return_1m"] for r in rows]},
                      {"key": "YTD", "name": "年初至今", "values": [r["return_ytd"] for r in rows]}]
            fids = [fact_id(r["series_id"], m) for r in rows for m in ("1M", "YTD")]
            default_title = f"{period} 各市場 1 個月與年初至今報酬"
        return ChartSpec(chart_id=chart_id, chart_type="bar" if preset == "returns_1m" else "grouped_bar",
                         title=title or default_title, categories=[r["name"] for r in rows], series=series,
                         unit="pct", source=MARKET_SOURCE, as_of=as_of, note="模擬資料", fact_ids=fids)

    if preset == "cumulative":
        months = store.wealth.months
        i = month_index(months, as_of)
        data = all_series(store)
        sids = series_ids or DEFAULT_CUMULATIVE
        unknown = [s for s in sids if s not in data]
        if unknown:
            raise ResearchError(f"找不到市場序列：{'、'.join(unknown)}")
        start = max(0, i - 11)
        cats = months[start:i + 1]
        out = []
        for sid in sids:
            nav, vals = 1.0, []
            for r in data[sid][start:i + 1]:
                nav *= 1 + r
                vals.append(rnd(nav - 1))
            out.append({"key": sid, "name": SERIES_NAME.get(sid, sid), "values": vals})
        return ChartSpec(chart_id=chart_id, chart_type="line", title=title or f"近 12 個月累積報酬（至 {period}）",
                         categories=cats, series=out, unit="pct", source=MARKET_SOURCE, as_of=as_of,
                         note="模擬資料；每月月報酬連乘", fact_ids=[fact_id(s, "1Y") for s in sids])

    # zscore
    res = detect_moves(as_of, store)
    checked = [c for c in res["checked"] if not series_ids or c["series_id"] in series_ids]
    return ChartSpec(chart_id=chart_id, chart_type="bar", title=title or f"{period} 本月報酬偏離幾個標準差",
                     categories=[c["name"] for c in checked],
                     series=[{"key": "z", "name": "標準差倍數", "values": [c["z"] for c in checked]}],
                     unit="sigma", source="detect_moves", as_of=as_of,
                     note=f"門檻 ±{res['threshold_sigma']:g}σ；過去 {res['lookback_months']} 個月",
                     fact_ids=[m["move_id"] for m in res["moves"]])


def chart_fact(spec: ChartSpec) -> Fact:
    return Fact(fact_id=spec.chart_id, kind="chart", label=spec.title,
                value={"categories": spec.categories, "series": spec.series}, unit=spec.unit, as_of=spec.as_of,
                source=spec.source, method="make_chart")
