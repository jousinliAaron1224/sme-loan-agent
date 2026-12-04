"""純程式試算；收入情境不改變貸款攤還條件。金額以元儲存。"""
from decimal import Decimal, ROUND_HALF_UP
import json

from ...config import DATA_DIR
from ...state import ActionError


def policy() -> dict:
    return json.loads((DATA_DIR / "personal-loan" / "policy.json").read_text(encoding="utf-8"))


def money(value) -> float:
    return float(Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def amortize(amount: int, months: int, annual_rate: float) -> dict:
    if amount <= 0 or months <= 0 or annual_rate < 0:
        raise ValueError("貸款條件必須為有效正值")
    principal, rate = Decimal(amount), Decimal(str(annual_rate)) / 12
    payment = principal / months if rate == 0 else principal * rate / (1 - (1 + rate) ** -months)
    payment = Decimal(str(money(payment)))
    balance, total = principal, Decimal(0)
    for month in range(months):
        interest = Decimal(str(money(balance * rate)))
        installment = balance + interest if month == months - 1 else payment
        balance -= installment - interest
        total += installment
    return {"amount": amount, "months": months, "annual_rate": annual_rate,
            "monthly_payment": float(payment), "final_payment": float(installment),
            "total_repayment": money(total), "total_interest": money(total - principal)}


LABELS = {"purpose": "借款用途", "amount": "預計借款金額", "income": "每月實領收入",
          "expenses": "每月生活支出（不含既有貸款月付）", "existing": "既有貸款月付", "buffer": "希望保留的生活緩衝",
          "deferred": "可延後支出", "months": "還款期數", "income_drop": "每月減少收入",
          "applicant": "申請人姓名（請使用虛構姓名）", "contact": "聯絡方式（請使用模擬資料）"}
BASIC = ["purpose", "amount", "income", "expenses", "existing", "buffer"]


def validate(values: dict, current: dict) -> dict:
    out = {}
    p = policy()
    for key, value in values.items():
        if key not in LABELS:
            raise ActionError("查無此欄位")
        if key == "income_drop" and value is None:
            out[key] = None
            continue
        if key in ("purpose", "applicant", "contact"):
            if not isinstance(value, str) or not value.strip() or len(value) > 200:
                raise ActionError(f"請填寫{LABELS[key]}")
            out[key] = value.strip()
            continue
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= 10_000_000 or value != int(value):
            raise ActionError(f"{LABELS[key]}須為有效的非負整數")
        if key == "amount" and not p["amount_min"] <= value <= p["amount_max"]:
            raise ActionError("模擬借款金額須介於 1 至 300 萬元")
        if key == "months" and value not in p["allowed_months"]:
            raise ActionError("請選擇畫面提供的還款期數")
        out[key] = int(value)
    merged = current | out
    if merged.get("amount") is not None and merged.get("deferred", 0) >= merged["amount"]:
        raise ActionError("可延後支出須小於預計借款金額")
    return out


def complete(values: dict) -> bool:
    return all(values.get(k) is not None and values.get(k) != "" for k in BASIC)


def pressure(loan: dict, values: dict, drop: int = 0) -> dict:
    income = max(0, values["income"] - drop)
    remaining = money(income - values["expenses"] - values["existing"] - loan["monthly_payment"])
    gap = money(remaining - values["buffer"])
    return {"income": income, "income_drop": drop, "monthly_payment": loan["monthly_payment"],
            "remaining": remaining, "buffer": values["buffer"], "buffer_margin": gap,
            "keeps_buffer": gap >= 0, "light": "green" if gap >= 0 else "yellow",
            "verdict": "仍保有生活緩衝" if gap >= 0 else "低於生活緩衝"}


def compare(values: dict) -> list[dict]:
    if not complete(values):
        return []
    p = policy()
    amount, months = values["amount"], values["months"]
    plans = [("original", "原始需求", amount, months, "依原始用途與借款金額試算。")]
    deferred = values.get("deferred", 0)
    if deferred and amount - deferred >= p["amount_min"]:
        plans.append(("adjusted", "延後可選支出", amount - deferred, months,
                      f"延後 {wan(deferred)}的可選支出，減少本金與利息。"))
    else:
        longer = next((m for m in p["allowed_months"] if m > months), None)
        if longer:
            plans.append(("adjusted", "延長還款期間", amount, longer, "延長期數降低月付，總利息增加。"))
        else:
            shorter = p["allowed_months"][-2]
            plans.append(("adjusted", "縮短還款期間", amount, shorter, "縮短期數減少總利息，月付增加；請比較緩衝是否足夠。"))
    drop = values.get("income_drop")
    if drop is None:
        drop = round(values["income"] * p["default_income_drop_ratio"])
    out = []
    for code, name, principal, term, reason in plans:
        loan = amortize(principal, term, p["annual_rate"])
        out.append(loan | {"code": code, "name": name, "reason": reason,
                           "baseline": pressure(loan, values), "stress": pressure(loan, values, drop),
                           "fee": p["fee"], "source": p["source"]})
    for loan in out:
        loan["interest_difference"] = money(loan["total_interest"] - out[0]["total_interest"])
    return out


def wan(value: float) -> str:
    # 元精度，避免四捨五入掩蓋生活緩衝的臨界差異。
    return f"{value / 10000:,.4f}".rstrip("0").rstrip(".") + " 萬元"
