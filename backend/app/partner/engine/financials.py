"""三年財報比率。比率 4 位小數、天數 1 位小數。"""
from __future__ import annotations


def _div(a, b):
    return None if not b else a / b


def _r(x, n=4):
    return None if x is None else round(x, n) + 0.0


def days(fy: dict):
    return (_div(fy["receivables"] * 365, fy["revenue"]), _div(fy["inventory"] * 365, fy["cogs"]),
            _div(fy["payables"] * 365, fy["cogs"]))


def ebit(fy: dict) -> int:
    return int(fy["revenue"] - fy["cogs"] - fy["opex"] - fy["depreciation"])


def ratios(fy: dict, prev: dict | None = None) -> dict:
    ca = int(fy["cash"] + fy["receivables"] + fy["inventory"] + fy["other_current_assets"])
    cl = int(fy["payables"] + fy["short_term_debt"] + fy["other_current_liabilities"])
    dso, dio, dpo = days(fy)
    growth = _div(fy["revenue"], prev["revenue"]) if prev else None
    return {"year": fy["year"], "source": fy["source"], "revenue": fy["revenue"], "net_income": fy["net_income"],
            "cash": fy["cash"], "total_assets": fy["total_assets"], "equity": fy["equity"],
            "current_ratio": _r(_div(ca, cl)), "quick_ratio": _r(_div(fy["cash"] + fy["receivables"], cl)),
            "debt_ratio": _r(_div(cl + fy["long_term_debt"], fy["total_assets"])),
            "interest_coverage": _r(_div(ebit(fy), fy["interest_expense"])),
            "gross_margin": _r(_div(fy["revenue"] - fy["cogs"], fy["revenue"])),
            "net_margin": _r(_div(fy["net_income"], fy["revenue"])),
            "revenue_growth": None if growth is None else _r(growth - 1),
            "dso": _r(dso, 1), "dio": _r(dio, 1), "dpo": _r(dpo, 1)}


def rows(fin: list[dict]) -> list[dict]:
    return [ratios(fy, fin[i - 1] if i else None) for i, fy in enumerate(fin)]
