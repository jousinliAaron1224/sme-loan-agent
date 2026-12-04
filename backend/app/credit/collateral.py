"""擔保與信保（F-60、R-C15，依據 KB-CR-07）。

- 擔保品放款值＝估值 × policy["collateral_ltv"][類型]（不動產 0.7、定存單 0.9、機器設備 0.3；工程預設）
- 中小企業認定（policy["sme_criteria"]）：製造業等 資本額 ≤ 8,000 萬 或 員工 < 200；其他行業 前一年營收 ≤ 1 億 或 員工 < 100
- 信保成數：申請信保而且符合中小企業認定 → policy["sme_guarantee_ratio"]（8 成），否則 0
- 涵蓋率 coverage_ratio＝(擔保放款值＋信保保證金額)／申請額度
保證人的身分證字號一律遮罩。
"""
from __future__ import annotations

from .masking import mask_obj
from .store import CreditStore


def sme_status(borrower: dict, prev_revenue: int | None, policy: dict) -> dict:
    crit = policy.get("sme_criteria") or {}
    cat = borrower.get("sme_category") or "other"
    emp = int(borrower.get("employees") or 0)
    if cat == "manufacturing":
        c = crit.get("manufacturing") or {}
        cap_ok = int(borrower.get("capital") or 0) <= int(c.get("capital_max", 80_000_000))
        emp_ok = emp < int(c.get("employees_max", 200))
        eligible = cap_ok or emp_ok
        reason = (f"製造業等：實收資本額 {int(borrower.get('capital') or 0):,} 元"
                  f"（上限 {int(c.get('capital_max', 80_000_000)):,}）、員工 {emp} 人（未滿 {c.get('employees_max', 200)}）")
    else:
        c = crit.get("other") or {}
        rev_ok = prev_revenue is not None and prev_revenue <= int(c.get("revenue_max", 100_000_000))
        emp_ok = emp < int(c.get("employees_max", 100))
        eligible = rev_ok or emp_ok
        reason = (f"其他行業：前一年營業額 {prev_revenue or 0:,} 元（上限 {int(c.get('revenue_max', 100_000_000)):,}）、"
                  f"員工 {emp} 人（未滿 {c.get('employees_max', 100)}）")
    return {"eligible": bool(eligible), "category": cat, "reason": reason + ("，符合" if eligible else "，不符合") + "中小企業認定"}


def evaluate_collateral(store: CreditStore, case_id: str, case_override: dict | None = None) -> dict:
    case = store.merged_case(case_id, case_override)
    policy = store.policy
    ltv = policy.get("collateral_ltv") or {}
    amount = int(case.get("requested_amount") or 0)
    items = []
    for c in store.collaterals(case.get("collateral_ids") or []):
        rate = float(ltv.get(c["type"], 0))
        items.append({"collateral_id": c["collateral_id"], "type": c["type"], "appraised_value": int(c["appraised_value"]),
                      "ltv": rate, "loan_value": int(round(c["appraised_value"] * rate)),
                      "lien_rank": c.get("lien_rank"), "owner": c.get("owner"), "description": c.get("description")})
    loan_value = sum(i["loan_value"] for i in items)
    borrower = store.borrower(case["customer_id"])
    fin = store.financials(case["customer_id"])
    sme = sme_status(borrower, int(fin[-1]["revenue"]) if fin else None, policy)
    requested = bool(case.get("sme_guarantee_requested"))
    ratio = float(policy.get("sme_guarantee_ratio", 0.8)) if requested and sme["eligible"] else 0.0
    guaranteed = int(round(amount * ratio))
    coverage = round((loan_value + guaranteed) / amount, 4) if amount else None
    return {
        "case_id": case_id, "amount": amount, "secured": bool(case.get("secured")),
        "items": items, "collateral_loan_value": loan_value,
        "collateral_coverage": round(loan_value / amount, 4) if amount else None,
        "sme": sme, "sme_guarantee_requested": requested, "guarantee_ratio": ratio, "guaranteed_amount": guaranteed,
        "coverage_ratio": coverage,
        "guarantors": mask_obj(case.get("guarantors") or []),
        "available_collaterals": [c["collateral_id"] for c in store.customer_collaterals(case["customer_id"])],
    }
