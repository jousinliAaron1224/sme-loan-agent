"""把一個案件的所有計算串起來（純讀取＋計算，不改狀態）。"""
from __future__ import annotations

from ..config import DEMO_DATE
from . import crossval, documents, financials, fivep, health, need, store


def effective_case(case_id: str, over: dict) -> dict:
    """原始案件套上選定方案與企業主輸入。"""
    c = store.case(case_id)
    for k in ("requested_amount", "tenor_months", "purpose_text", "facility_type", "purpose_code"):
        if over.get(k) is not None:
            c[k] = over[k]
    p = store.product(over.get("product_code"))
    c["product_code"] = over.get("product_code")
    if p:
        c["sme_guarantee_requested"] = bool(p["sme_guarantee"]["required"])
        c["secured"] = bool(p["eligibility"].get("has_collateral"))
        c["documents_extra"] = list(p["documents_extra"])
        c["guarantee_ratio"] = p["sme_guarantee"]["ratio"] if p["sme_guarantee"]["required"] else 0
        if c["secured"] and not c["collateral_ids"]:
            c["collateral_ids"] = [x["collateral_id"] for x in store.collateral_of(c["customer_id"])]
        if not c["secured"]:
            c["collateral_ids"] = []
    return c


def doc_list(case: dict, docs: dict) -> dict:
    bank, _ = store.short_debt(case["customer_id"])
    return documents.checklist(case, docs, store.policy(), store.documents_plain(), DEMO_DATE,
                               bank + int(case["requested_amount"]))


def run(case: dict) -> dict:
    cid, pol = case["customer_id"], store.policy()
    b, fin, vat, mon = store.borrower(cid), store.financials(cid), store.vat(cid), store.monthly(cid)
    jc, ext = store.jcic(cid), store.external(cid)
    cv = crossval.run(fin, vat, mon, pol)
    bank, other = store.short_debt(cid)
    nd = need.compute(fin, vat, cv, bank, other, sum(int(o["balance"]) for o in jc["other_bank_loans"]), case, pol)
    cov = fivep.coverage(case, store.collateral(case["collateral_ids"]), case.get("guarantee_ratio", pol["sme_guarantee_ratio"]), pol)
    rows = financials.rows(fin)
    fp = fivep.score(case, b, jc, ext, rows, cv, nd, cov, pol, DEMO_DATE)
    return {"borrower": b, "financials": rows, "crossval": cv, "need": nd, "coverage": cov, "fivep": fp, "jcic": jc,
            "external": ext, "issues": health.issues(cv, fp, jc, b, store.supplements())}
