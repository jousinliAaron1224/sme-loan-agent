"""文件齊備（F-55、R-C01、R-C02，依據 KB-CR-03）。

應備文件依 policy["documents"] 的 when：
- always：每件都要
- secured：擔保授信（case.secured）
- audited_threshold：總授信（本行既有貸款餘額＋本案）≥ policy["audited_fs_threshold"]（3,000 萬）
- sme_guarantee：申請信保（case.sme_guarantee_requested）
- guarantor：有保證人（case.guarantors 非空）
"""
from __future__ import annotations

from .store import CreditStore

REASONS = {
    "always": "每件授信都要",
    "secured": "擔保授信要附擔保品權狀與估價報告",
    "audited_threshold": "總授信（含本案）達 {threshold:,} 元，要附會計師查核報告",
    "sme_guarantee": "申請送中小企業信用保證基金保證",
    "guarantor": "本案有保證人",
}


def total_credit_for(store: CreditStore, case: dict) -> int:
    """總授信＝本行既有貸款餘額（seed loans.json）＋本案申請金額。"""
    existing = sum(int(ln.get("outstanding") or 0) for ln in store.bank_loans(case["customer_id"]))
    return existing + int(case.get("requested_amount") or 0)


def required_documents(case: dict, policy: dict, total_credit: int) -> list[dict]:
    threshold = int(policy.get("audited_fs_threshold", 30_000_000))
    flags = {
        "always": True,
        "secured": bool(case.get("secured")),
        "audited_threshold": total_credit >= threshold,
        "sme_guarantee": bool(case.get("sme_guarantee_requested")),
        "guarantor": bool(case.get("guarantors")),
    }
    out = []
    for d in policy.get("documents") or []:
        when = d.get("when", "always")
        if flags.get(when, False):
            out.append({"code": d["code"], "name": d["name"],
                        "reason": REASONS.get(when, when).format(threshold=threshold),
                        "basis": d.get("basis", "KB-CR-03")})
    return out


def check_documents(store: CreditStore, case_id: str, case_override: dict | None = None) -> dict:
    case = store.merged_case(case_id, case_override)
    total = total_credit_for(store, case)
    required = required_documents(case, store.policy, total)
    received = sorted(set(case.get("documents_received") or []))
    missing = [r for r in required if r["code"] not in received]
    return {
        "case_id": case_id, "total_credit": total,
        "audited_fs_threshold": int(store.policy.get("audited_fs_threshold", 30_000_000)),
        "required": required, "received": received, "missing": missing, "complete": not missing,
    }
