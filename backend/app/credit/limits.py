"""同一人、同一關係人、同一關係企業授信限額（R-C06、T-HN-046，依據 KB-CR-05、KB-REG-05；示範內規）。

上限＝policy["bank_net_worth"]（示範銀行淨值）× 比例：
- 同一人（借戶本身，法人）：總額 same_person_ratio.legal_total、無擔保 legal_unsecured
- 同一關係人（借戶＋same_related_parties＋related_companies）：same_related_ratio.total／unsecured
- 同一關係企業（借戶＋related_companies）：same_group_ratio.total／unsecured
「含本案」：借戶本身的餘額＝本行既有貸款餘額（seed loans.json，視為無擔保）＋本案 amount；
本案無擔保時也加進無擔保合計。關係人、關係企業的 credit_balance 一律當無擔保（保守）。
"""
from __future__ import annotations

from .store import CreditStore


def related_limits(store: CreditStore, case_id: str, amount: int, secured: bool, policy: dict | None = None) -> dict:
    policy = policy or store.policy
    case = store.case(case_id)
    cid = case["customer_id"]
    b = store.borrower(cid)
    nw = float(policy.get("bank_net_worth", 0))
    existing = sum(int(ln.get("outstanding") or 0) for ln in store.bank_loans(cid))
    own_total = existing + int(amount)
    own_unsecured = existing + (0 if secured else int(amount))
    related_people = sum(int(p.get("credit_balance") or 0) for p in b.get("same_related_parties") or [])
    related_cos = sum(int(c.get("credit_balance") or 0) for c in b.get("related_companies") or [])
    sp = policy.get("same_person_ratio") or {}
    sr = policy.get("same_related_ratio") or {}
    sg = policy.get("same_group_ratio") or {}
    rows = [
        ("same_person_total", "同一人授信總餘額", sp.get("legal_total", 0.15), own_total),
        ("same_person_unsecured", "同一人無擔保授信總餘額", sp.get("legal_unsecured", 0.05), own_unsecured),
        ("same_related_total", "同一關係人授信總餘額", sr.get("total", 0.40), own_total + related_people + related_cos),
        ("same_related_unsecured", "同一關係人無擔保授信總餘額", sr.get("unsecured", 0.10),
         own_unsecured + related_people + related_cos),
        ("same_group_total", "同一關係企業授信總餘額", sg.get("total", 0.40), own_total + related_cos),
        ("same_group_unsecured", "同一關係企業無擔保授信總餘額", sg.get("unsecured", 0.15), own_unsecured + related_cos),
    ]
    checks = []
    for kind, label, ratio, total in rows:
        limit = int(round(nw * float(ratio)))
        checks.append({"kind": kind, "label": label, "ratio": float(ratio), "limit": limit,
                       "total_with_case": int(total), "ok": total <= limit})
    return {"case_id": case_id, "amount": int(amount), "secured": bool(secured), "bank_net_worth": int(nw),
            "existing_bank_loans": existing, "related_parties_balance": related_people,
            "related_companies_balance": related_cos, "checks": checks, "ok": all(c["ok"] for c in checks)}
