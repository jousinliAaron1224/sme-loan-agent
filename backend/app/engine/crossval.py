"""交叉比對：帳（財報）、票（401）、錢（存摺入帳）。只列數字、差異與可能原因，不下結論。門檻在 policy["crossval"]。"""
from __future__ import annotations

from .financials import days

META = {
    "X-01": ("high", "財報營收與 401 銷售額"), "X-02": ("high", "營收成長與存摺入帳成長"),
    "X-03": ("medium", "401 銷售額與存摺入帳"), "X-04": ("medium", "應收帳款成長與營收成長"),
    "X-05": ("medium", "毛利率變化"), "X-06": ("medium", "存貨天數變化"), "X-07": ("low", "近 3 個月存款餘額變化"),
}
CAUSES = {
    "X-01": ["收款或開立發票時間點不同", "有出口或免稅銷售", "關係企業交易", "財報或申報有誤"],
    "X-02": ["貨款存入其他銀行帳戶", "客戶付款時間變長", "營收認列時間點不同", "關係企業交易"],
    "X-03": ["貨款存入其他銀行帳戶", "現金收款", "票據或第三方支付"],
    "X-04": ["放寬客戶付款時間", "大客戶付款延遲", "營收認列時間點不同"],
    "X-05": ["產品組合改變", "原料價格變動", "成本歸類改變", "調整售價"],
    "X-06": ["提前備料", "商品銷售較慢", "原料庫存增加"],
    "X-07": ["資金移到其他銀行", "大額支出或還款", "季節性因素"],
}
SOURCES = {"X-01": ["財報", "401"], "X-02": ["財報", "存摺"], "X-03": ["401", "存摺"], "X-04": ["財報"],
           "X-05": ["財報"], "X-06": ["財報"], "X-07": ["存摺"]}


def vat_annual(vat: list[dict]) -> dict[int, int]:
    """401 銷售額年度合計（只算六期齊全的年度）。"""
    tot: dict[int, int] = {}
    cnt: dict[int, int] = {}
    for v in vat:
        tot[v["year"]] = tot.get(v["year"], 0) + int(v["sales"])
        cnt[v["year"]] = cnt.get(v["year"], 0) + 1
    return {y: t for y, t in tot.items() if cnt[y] >= 6}


def _growth(a, b):
    return None if not b else a / b - 1


def run(fin: list[dict], vat: list[dict], monthly: list[dict], policy: dict) -> dict:
    th = policy["crossval"]
    cur, prev = fin[-1], fin[-2]
    y, py = cur["year"], prev["year"]
    sales = vat_annual(vat).get(y)
    inflow = {k: sum(int(m["inflow"]) for m in monthly if m["month"].startswith(f"{k}-")) for k in (y, py)}
    checks = []

    def add(fid, a_label, a, b_label, b, unit, diff, triggered):
        sev, title = META[fid]
        checks.append({"id": fid, "title": title, "severity": sev, "a": {"label": a_label, "value": a},
                       "b": {"label": b_label, "value": b}, "unit": unit,
                       "diff": None if diff is None else round(diff, 4) + 0.0, "triggered": bool(triggered),
                       "light": "green" if not triggered else {"high": "red", "medium": "yellow", "low": "yellow"}[sev],
                       "causes": CAUSES[fid], "sources": SOURCES[fid]})

    rev = cur["revenue"]
    rev_g, in_g = _growth(rev, prev["revenue"]), _growth(inflow[y], inflow[py])
    if sales:
        d = (rev - sales) / sales
        add("X-01", f"{y} 財報營收", rev, f"{y} 401 銷售額", sales, "money", d, abs(d) > th["x01_diff"])
    if rev_g is not None and in_g is not None:
        add("X-02", f"{y} 營收成長", round(rev_g, 4), f"{y} 入帳成長", round(in_g, 4), "pct", rev_g - in_g,
            abs(rev_g - in_g) > th["x02_gap"])
    if sales:
        ratio = inflow[y] / sales
        add("X-03", f"{y} 401 銷售額", sales, f"{y} 存摺入帳", inflow[y], "money", ratio - 1, ratio < th["x03_ratio"])
    dso, dio, _ = days(cur)
    dso_p, dio_p, _ = days(prev)
    rec_g = _growth(cur["receivables"], prev["receivables"])
    if rec_g is not None and rev_g is not None:
        add("X-04", f"{y} 應收帳款成長", round(rec_g, 4), f"{y} 營收成長", round(rev_g, 4), "pct", rec_g - rev_g,
            rec_g - rev_g > th["x04_gap"] or (dso or 0) - (dso_p or 0) > th["x04_dso_days"])
    gm, gm_p = (rev - cur["cogs"]) / rev, (prev["revenue"] - prev["cogs"]) / prev["revenue"]
    add("X-05", f"{py} 毛利率", round(gm_p, 4), f"{y} 毛利率", round(gm, 4), "pct", gm - gm_p,
        abs(gm - gm_p) > th["x05_margin_change"])
    if dio is not None and dio_p is not None:
        add("X-06", f"{py} 存貨天數", round(dio_p, 1), f"{y} 存貨天數", round(dio, 1), "days", dio - dio_p,
            dio - dio_p > th["x06_dio_days"])
    avg = [int(m["avg_daily_balance"]) for m in monthly]
    if len(avg) >= 12:
        b3, p9 = sum(avg[-3:]) / 3, sum(avg[-12:-3]) / 9
        add("X-07", "前 9 個月平均餘額", round(p9), "近 3 個月平均餘額", round(b3), "money", (b3 - p9) / p9,
            (p9 - b3) / p9 > th["x07_drop"])
    hits = [c for c in checks if c["triggered"]]
    return {"year": y, "flows": {"revenue": rev, "vat": sales, "inflow": inflow[y]}, "checks": checks, "findings": hits,
            "high": sum(c["severity"] == "high" for c in hits), "medium": sum(c["severity"] == "medium" for c in hits),
            "low": sum(c["severity"] == "low" for c in hits)}
