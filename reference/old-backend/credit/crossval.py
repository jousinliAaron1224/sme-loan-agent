"""三流交叉驗證（F-58、T-HN-043、README 13.5.3）：帳流（財報）、發票流（401）、金流（本行入帳）。

比對年度用最近完整年度（財報最後一年，目前 2025）；X-02 用 2025 vs 2024；
X-07 用最近 3 個月 vs 前 9 個月的日均餘額（as_of 2026-11-30 → 2026-09～11 vs 2025-12～2026-08）。
每個疑點只列兩個數字、差異與「可能原因」（固定清單），**不下結論**，note 一律「待 RM 查證」。

| 代號 | a | b | diff | diff_pct | 觸發 |
|---|---|---|---|---|---|
| X-01 | 財報營收 | 401 銷項 | a－b | (a－b)／b | abs(diff_pct) > x01_diff |
| X-02 | 財報營收成長率 | 本行入帳成長率 | a－b（百分點，小數） | 同 diff | abs(diff) > x02_gap |
| X-03 | 401 銷項 | 本行入帳 | a－b | b／a（入帳占銷項比例） | b／a < x03_ratio |
| X-04 | 應收帳款成長率 | 營收成長率 | a－b | 同 diff | diff > x04_gap 或 DSO 增加 > x04_dso_days |
| X-05 | 前一年毛利率 | 今年毛利率 | b－a | 同 diff | abs(diff) > x05_margin_change |
| X-06 | 前一年 DIO | 今年 DIO | b－a（天） | b／a－1 | diff > x06_dio_days |
| X-07 | 前 9 個月日均餘額平均 | 最近 3 個月日均餘額平均 | b－a | (b－a)／a | (a－b)／a > x07_drop |
"""
from __future__ import annotations

from .financials import days
from .relationship import summarize_monthly
from .store import CreditStore

HIGH, MEDIUM, LOW = "high", "medium", "low"
NOTE = "待 RM 查證"

META = {
    "X-01": (HIGH, "財報營收 vs 401 銷項", ["他行帳戶或現金收款", "營收認列時點不同", "關係人交易", "出口零稅率或免稅銷售",
                                         "財報或申報錯誤"]),
    "X-02": (HIGH, "財報營收成長率 vs 本行入帳成長率", ["他行帳戶", "收款條件改變（應收增加）", "認列時點", "關係人交易"]),
    "X-03": (MEDIUM, "401 銷項 vs 本行入帳", ["他行帳戶", "現金收款", "票據或第三方支付", "收款延遲"]),
    "X-04": (MEDIUM, "應收帳款成長 vs 營收成長", ["收款條件放寬", "大客戶付款延遲", "呆帳未提列", "認列時點"]),
    "X-05": (MEDIUM, "毛利率年度變化", ["產品組合改變", "原料價格波動", "成本歸類改變", "售價調整"]),
    "X-06": (MEDIUM, "存貨天數變化", ["備貨策略改變", "滯銷存貨", "原料囤積", "盤點差異"]),
    "X-07": (LOW, "本行存款日均餘額變化", ["資金移往他行", "大額支出或還款", "營運資金吃緊", "季節性"]),
}


def _r4(x):
    return None if x is None else round(x, 4) + 0.0  # + 0.0：不輸出 -0.0


def _finding(fid: str, period: str, a_label: str, a, b_label: str, b, diff, diff_pct, threshold, triggered: bool,
             **extra) -> dict:
    severity, title, causes = META[fid]
    return {"finding_id": fid, "severity": severity, "title": title, "period": period,
            "a": {"label": a_label, "value": a}, "b": {"label": b_label, "value": b},
            "diff": diff, "diff_pct": diff_pct, "threshold": threshold, "triggered": bool(triggered),
            "possible_causes": list(causes), "note": NOTE, **extra}


def vat_annual(vat: list[dict]) -> dict[int, int]:
    """401 銷項年度合計（只算有 6 期的完整年度）。"""
    totals: dict[int, int] = {}
    counts: dict[int, int] = {}
    for v in vat:
        totals[v["year"]] = totals.get(v["year"], 0) + int(v["sales"])
        counts[v["year"]] = counts.get(v["year"], 0) + 1
    return {y: t for y, t in totals.items() if counts[y] >= 6}


def run_checks(fin_years: list[dict], vat: list[dict], monthly: list[dict], policy: dict,
               as_of: str | None = None) -> dict:
    """fin_years 年度升冪（至少 2 年）；monthly 是 account_monthly 的列；as_of 沒給就用 monthly 最後一個月。"""
    th = policy.get("crossval") or {}
    latest, prev = fin_years[-1], fin_years[-2]
    y, py = latest["year"], prev["year"]
    vat_y = vat_annual(vat)
    inflow = {yr: int(sum(m["inflow"] for m in monthly if m["month"].startswith(f"{yr}-"))) for yr in (y, py)}
    checks = []

    # X-01 財報營收 vs 401 銷項
    rev, sales = latest["revenue"], vat_y.get(y)
    if sales:
        diff = rev - sales
        pct = diff / sales
        checks.append(_finding("X-01", str(y), f"{y} 年財報營收", rev, f"{y} 年 401 銷項合計", sales, diff, _r4(pct),
                               th.get("x01_diff", 0.10), abs(pct) > th.get("x01_diff", 0.10)))
    else:
        checks.append(_finding("X-01", str(y), f"{y} 年財報營收", rev, f"{y} 年 401 銷項合計", None, None, None,
                               th.get("x01_diff", 0.10), False, skipped="沒有完整年度的 401 資料"))

    # X-02 財報營收成長率 vs 本行入帳成長率
    rev_g = rev / prev["revenue"] - 1 if prev["revenue"] else None
    in_g = inflow[y] / inflow[py] - 1 if inflow[py] else None
    if rev_g is not None and in_g is not None:
        gap = rev_g - in_g
        checks.append(_finding("X-02", f"{y} vs {py}", f"{y} 年財報營收成長率", _r4(rev_g), f"{y} 年本行入帳成長率",
                               _r4(in_g), _r4(gap), _r4(gap), th.get("x02_gap", 0.20),
                               abs(gap) > th.get("x02_gap", 0.20),
                               detail={"inflow_prev": inflow[py], "inflow_latest": inflow[y],
                                       "revenue_prev": prev["revenue"], "revenue_latest": rev}))
    else:
        checks.append(_finding("X-02", f"{y} vs {py}", f"{y} 年財報營收成長率", _r4(rev_g), f"{y} 年本行入帳成長率",
                               _r4(in_g), None, None, th.get("x02_gap", 0.20), False, skipped="缺入帳或營收資料"))

    # X-03 401 銷項 vs 本行入帳
    if sales:
        ratio = inflow[y] / sales
        checks.append(_finding("X-03", str(y), f"{y} 年 401 銷項合計", sales, f"{y} 年本行入帳合計", inflow[y],
                               sales - inflow[y], _r4(ratio), th.get("x03_ratio", 0.5), ratio < th.get("x03_ratio", 0.5)))
    else:
        checks.append(_finding("X-03", str(y), f"{y} 年 401 銷項合計", None, f"{y} 年本行入帳合計", inflow[y], None, None,
                               th.get("x03_ratio", 0.5), False, skipped="沒有完整年度的 401 資料"))

    # X-04 應收帳款成長 vs 營收成長（或 DSO 增加）
    dso_l, dio_l, _ = days(latest)
    dso_p, dio_p, _ = days(prev)
    rec_g = latest["receivables"] / prev["receivables"] - 1 if prev["receivables"] else None
    dso_change = round(dso_l - dso_p, 1) if None not in (dso_l, dso_p) else None
    gap4 = None if rec_g is None or rev_g is None else rec_g - rev_g
    trig4 = (gap4 is not None and gap4 > th.get("x04_gap", 0.20)) or \
            (dso_change is not None and dso_change > th.get("x04_dso_days", 30))
    checks.append(_finding("X-04", f"{y} vs {py}", f"{y} 年應收帳款成長率", _r4(rec_g), f"{y} 年營收成長率", _r4(rev_g),
                           _r4(gap4), _r4(gap4), th.get("x04_gap", 0.20), trig4,
                           detail={"dso_prev": round(dso_p, 1) if dso_p is not None else None,
                                   "dso_latest": round(dso_l, 1) if dso_l is not None else None,
                                   "dso_change": dso_change, "dso_threshold_days": th.get("x04_dso_days", 30),
                                   "receivables_prev": prev["receivables"], "receivables_latest": latest["receivables"]}))

    # X-05 毛利率
    gm_p = (prev["revenue"] - prev["cogs"]) / prev["revenue"] if prev["revenue"] else None
    gm_l = (rev - latest["cogs"]) / rev if rev else None
    d5 = None if None in (gm_p, gm_l) else gm_l - gm_p
    checks.append(_finding("X-05", f"{y} vs {py}", f"{py} 年毛利率", _r4(gm_p), f"{y} 年毛利率", _r4(gm_l), _r4(d5), _r4(d5),
                           th.get("x05_margin_change", 0.08),
                           d5 is not None and abs(d5) > th.get("x05_margin_change", 0.08)))

    # X-06 存貨天數
    d6 = None if None in (dio_l, dio_p) else dio_l - dio_p
    checks.append(_finding("X-06", f"{y} vs {py}", f"{py} 年 DIO（天）", None if dio_p is None else round(dio_p, 1),
                           f"{y} 年 DIO（天）", None if dio_l is None else round(dio_l, 1),
                           None if d6 is None else round(d6, 1) + 0.0,
                           _r4(dio_l / dio_p - 1) if dio_p else None, th.get("x06_dio_days", 45),
                           d6 is not None and d6 > th.get("x06_dio_days", 45)))

    # X-07 存款日均餘額
    s = summarize_monthly(monthly, as_of or (monthly[-1]["month"] + "-28" if monthly else "2026-11-30"))
    a7, b7 = s["avg_daily_balance_prev_9m"], s["avg_daily_balance_3m"]
    if a7 and b7 is not None:
        drop = (a7 - b7) / a7
        period = f"{s['last3_months'][0]}～{s['last3_months'][-1]} vs {s['prev9_months'][0]}～{s['prev9_months'][-1]}"
        checks.append(_finding("X-07", period, "前 9 個月日均餘額平均", a7, "最近 3 個月日均餘額平均", b7, b7 - a7,
                               _r4(-drop), th.get("x07_drop", 0.40), drop > th.get("x07_drop", 0.40)))
    else:
        checks.append(_finding("X-07", "", "前 9 個月日均餘額平均", a7, "最近 3 個月日均餘額平均", b7, None, None,
                               th.get("x07_drop", 0.40), False, skipped="帳戶月資料不足"))

    findings = [c for c in checks if c["triggered"]]
    return {"checks": checks, "findings": findings,
            "high_count": sum(1 for f in findings if f["severity"] == HIGH),
            "medium_count": sum(1 for f in findings if f["severity"] == MEDIUM),
            "low_count": sum(1 for f in findings if f["severity"] == LOW)}


def cross_validate(store: CreditStore, case_id: str) -> dict:
    case = store.case(case_id)
    cid = case["customer_id"]
    res = run_checks(store.financials(cid), store.vat(cid), store.monthly(cid), store.policy, store.as_of)
    return {"case_id": case_id, "customer_id": cid, **res,
            "note": "疑點只列比對數字與可能原因，不下結論；由 RM 查證後寫進報告第 6 段"}
