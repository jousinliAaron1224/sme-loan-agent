"""財務分析（F-56、T-HN-041）：三年財報比率與警示。

公式（計畫第 4 節）：
- 流動資產＝cash＋receivables＋inventory＋other_current_assets
- 流動負債＝payables＋short_term_debt＋other_current_liabilities
- 流動比率＝流動資產／流動負債；速動比率＝(cash＋receivables)／流動負債
- 負債比＝(流動負債＋long_term_debt)／total_assets
- EBIT＝revenue－cogs－opex－depreciation；利息保障倍數＝EBIT／interest_expense（利息 0 → None）
- DSO＝receivables／revenue×365；DIO＝inventory／cogs×365；DPO＝payables／cogs×365
- 營運週轉天數＝DSO＋DIO－DPO；營運資金＝流動資產－流動負債
比率 4 位小數、天數 1 位小數、金額整數。
"""
from __future__ import annotations

from .store import CreditStore

# 財務警示門檻（工程預設）
FLAG_RULES = {
    "current_ratio_min": 1.0,
    "debt_ratio_max": 0.7,
    "interest_coverage_min": 2.0,
    "dso_increase_days": 30,
    "revenue_drop": -0.10,
}


def _div(a: float, b: float) -> float | None:
    return None if not b else a / b


def _r4(x: float | None) -> float | None:
    return None if x is None else round(x, 4) + 0.0  # + 0.0：不輸出 -0.0


def _r1(x: float | None) -> float | None:
    return None if x is None else round(x, 1) + 0.0


def current_assets(fy: dict) -> int:
    return int(fy["cash"] + fy["receivables"] + fy["inventory"] + fy["other_current_assets"])


def current_liabilities(fy: dict) -> int:
    return int(fy["payables"] + fy["short_term_debt"] + fy["other_current_liabilities"])


def ebit(fy: dict) -> int:
    return int(fy["revenue"] - fy["cogs"] - fy["opex"] - fy["depreciation"])


def days(fy: dict) -> tuple[float | None, float | None, float | None]:
    dso = _div(fy["receivables"] * 365, fy["revenue"])
    dio = _div(fy["inventory"] * 365, fy["cogs"])
    dpo = _div(fy["payables"] * 365, fy["cogs"])
    return dso, dio, dpo


def ratios(fy: dict, prev: dict | None = None) -> dict:
    ca, cl = current_assets(fy), current_liabilities(fy)
    dso, dio, dpo = days(fy)
    cycle = None if None in (dso, dio, dpo) else dso + dio - dpo
    return {
        "current_assets": ca,
        "current_liabilities": cl,
        "current_ratio": _r4(_div(ca, cl)),
        "quick_ratio": _r4(_div(fy["cash"] + fy["receivables"], cl)),
        "debt_ratio": _r4(_div(cl + fy["long_term_debt"], fy["total_assets"])),
        "ebit": ebit(fy),
        "interest_coverage": _r4(_div(ebit(fy), fy["interest_expense"])) if fy.get("interest_expense") else None,
        "revenue_growth": _r4(_div(fy["revenue"], prev["revenue"]) - 1) if prev and prev.get("revenue") else None,
        "gross_margin": _r4(_div(fy["revenue"] - fy["cogs"], fy["revenue"])),
        "net_margin": _r4(_div(fy["net_income"], fy["revenue"])),
        "dso": _r1(dso),
        "dio": _r1(dio),
        "dpo": _r1(dpo),
        "cycle_days": _r1(cycle),
        "working_capital": ca - cl,
    }


def year_rows(fin_years: list[dict]) -> list[dict]:
    """財報（年度升冪）→ 每年一列：年度、來源、原始數字、比率。"""
    rows = []
    prev = None
    for fy in fin_years:
        rows.append({"year": fy["year"], "source": fy.get("source"),
                     **{k: fy[k] for k in ("revenue", "cogs", "opex", "depreciation", "interest_expense", "net_income",
                                           "cash", "receivables", "inventory", "total_assets", "equity",
                                           "short_term_debt", "long_term_debt")},
                     **ratios(fy, prev)})
        prev = fy
    return rows


def flags_for(rows: list[dict]) -> list[dict]:
    out = []
    for i, r in enumerate(rows):
        y = r["year"]
        if r["current_ratio"] is not None and r["current_ratio"] < FLAG_RULES["current_ratio_min"]:
            out.append({"metric": "current_ratio", "year": y, "value": r["current_ratio"],
                        "threshold": FLAG_RULES["current_ratio_min"], "message": "流動比率低於 1，短期償債能力偏弱"})
        if r["debt_ratio"] is not None and r["debt_ratio"] > FLAG_RULES["debt_ratio_max"]:
            out.append({"metric": "debt_ratio", "year": y, "value": r["debt_ratio"],
                        "threshold": FLAG_RULES["debt_ratio_max"], "message": "負債比偏高"})
        if r["interest_coverage"] is not None and r["interest_coverage"] < FLAG_RULES["interest_coverage_min"]:
            out.append({"metric": "interest_coverage", "year": y, "value": r["interest_coverage"],
                        "threshold": FLAG_RULES["interest_coverage_min"], "message": "利息保障倍數偏低"})
        if r["net_margin"] is not None and r["net_margin"] < 0:
            out.append({"metric": "net_margin", "year": y, "value": r["net_margin"], "threshold": 0,
                        "message": "本年度虧損"})
        if r["revenue_growth"] is not None and r["revenue_growth"] < FLAG_RULES["revenue_drop"]:
            out.append({"metric": "revenue_growth", "year": y, "value": r["revenue_growth"],
                        "threshold": FLAG_RULES["revenue_drop"], "message": "營收衰退超過 10%"})
        if i > 0 and r["dso"] is not None and rows[i - 1]["dso"] is not None:
            change = round(r["dso"] - rows[i - 1]["dso"], 1)
            if change > FLAG_RULES["dso_increase_days"]:
                out.append({"metric": "dso", "year": y, "value": r["dso"], "threshold": FLAG_RULES["dso_increase_days"],
                            "change": change, "message": f"應收帳款天數比前一年增加 {change} 天"})
    return out


def analyze_financials(store: CreditStore, case_id: str) -> dict:
    case = store.case(case_id)
    rows = year_rows(store.financials(case["customer_id"]))
    return {"case_id": case_id, "customer_id": case["customer_id"], "years": rows, "flags": flags_for(rows),
            "formulas": {
                "current_ratio": "流動資產／流動負債", "quick_ratio": "(現金＋應收帳款)／流動負債",
                "debt_ratio": "(流動負債＋長期借款)／資產總額", "interest_coverage": "EBIT／利息費用",
                "dso": "應收帳款／營收×365", "dio": "存貨／銷貨成本×365", "dpo": "應付帳款／銷貨成本×365",
                "cycle_days": "DSO＋DIO－DPO"}}
