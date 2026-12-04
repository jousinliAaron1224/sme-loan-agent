"""授信條件建議（F-65，依據 KB-CR-08）：額度、期限、還款方式、利率區間、承諾條件、核決層級。

amount 超過 wc_cap × 1.5 照樣回（不在這裡擋，交給合規檢查 R-C08）。
預設條件依案件狀況加上（信保、保證人、擔保品、利害關係人），RM 或 Agent 給的 conditions 接在後面（不重複）。
結果只是「建議」，不是核准（鐵律 13）。
"""
from __future__ import annotations

from .approval import approval_level
from .store import CreditStore


def default_conditions(case: dict, borrower: dict, policy: dict) -> list[str]:
    out = []
    if case.get("secured") and case.get("collateral_ids"):
        out.append(f"提供擔保品 {'、'.join(case['collateral_ids'])} 設定質權或抵押權")
    if case.get("sme_guarantee_requested"):
        out.append(f"送中小企業信用保證基金保證 {int(round(float(policy.get('sme_guarantee_ratio', 0.8)) * 10))} 成")
    if case.get("guarantors"):
        out.append("由" + "、".join(g.get("name", "") for g in case["guarantors"]) + "擔任連帶保證人")
    if borrower.get("bank_interested_party"):
        out.append("利害關係人授信：利率不低於同評等利率區間下限，條件不得優於同類授信對象")
    return out


def propose_terms(store: CreditStore, case_id: str, amount: int, need: dict, score: dict,
                  case_override: dict | None = None, conditions: list[str] | None = None,
                  tenor_months: int | None = None) -> dict:
    case = store.merged_case(case_id, case_override)
    borrower = store.borrower(case["customer_id"])
    policy = store.policy
    amount = int(amount)
    conds = default_conditions(case, borrower, policy)
    for c in conditions or []:
        if c and c not in conds:
            conds.append(c)
    rating = score.get("rating")
    secured = bool(case.get("secured"))
    wc_cap = need.get("wc_cap")
    return {
        "case_id": case_id, "amount": amount, "requested_amount": int(case.get("requested_amount") or 0),
        "facility_type": case.get("facility_type"),
        "tenor_months": int(tenor_months or case.get("tenor_months") or 12),
        "repayment": case.get("repayment"), "secured": secured,
        "collateral_ids": list(case.get("collateral_ids") or []),
        "rate_band": list(score.get("rate_band") or []), "rating": rating,
        "conditions": conds,
        "approval_level": approval_level(policy, amount, secured, rating),
        "wc_cap": wc_cap,
        "amount_to_cap": round(amount / wc_cap, 4) if wc_cap else None,
        "interested_party": bool(borrower.get("bank_interested_party")),
        "note": "建議，不是核准",
    }
