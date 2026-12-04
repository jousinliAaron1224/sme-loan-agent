"""信保試算：保證成數、保證手續費、月付金（等額本息）、總成本。全部由程式計算。"""
from __future__ import annotations


def monthly_payment(principal: int, annual_rate_pct: float, months: int) -> int:
    if principal <= 0 or months <= 0:
        return 0
    r = annual_rate_pct / 100 / 12
    if r == 0:
        return round(principal / months)
    return round(principal * r / (1 - (1 + r) ** -months))


def guarantee_fee(principal: int, ratio: float, fee_rate: float, months: int) -> int:
    """年費率 × 金額 × 保證成數 × 年數。"""
    return round(fee_rate * principal * ratio * months / 12)


def estimate(product: dict, amount: int, months: int) -> dict:
    if amount <= 0 or amount > product["amount_max"]:
        raise ValueError(f"申請金額須介於 1 至 {product['amount_max'] / 10000:,.0f} 萬元")
    if months <= 0 or months > product["tenor_months_max"]:
        raise ValueError(f"借款期間須介於 1 至 {product['tenor_months_max']} 個月")
    g = product["sme_guarantee"]
    lo, hi = product["rate_range"]
    pay = [monthly_payment(amount, lo, months), monthly_payment(amount, hi, months)]
    ratio = g["ratio"] if g["required"] else 0
    fees = [guarantee_fee(amount, ratio, f, months) for f in g["fee_rate_range"]]
    interest = [p * months - amount for p in pay]
    return {"code": product["code"], "amount": amount, "months": months, "rate_range": [lo, hi],
            "guarantee_ratio": ratio, "guaranteed_amount": round(amount * ratio), "fee_range": fees,
            "fee_rate_range": g["fee_rate_range"], "monthly_range": pay, "interest_range": interest,
            "total_cost_range": [interest[0] + fees[0], interest[1] + fees[1]]}
