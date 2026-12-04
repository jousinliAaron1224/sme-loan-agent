"""外部與聯徵（F-58、R-C10）：只讀模擬資料（simulated: true），不連任何外部服務（F-76 不做）。

拒絕往來 → stop=True（流程停，不能承作）；其他負面資訊只列 warnings，不下結論。
"""
from __future__ import annotations

from datetime import date

from .store import CreditStore


def _within_12m(day: str, as_of: str) -> bool:
    try:
        d, a = date.fromisoformat(day), date.fromisoformat(as_of)
    except ValueError:
        return False
    return 0 <= (a - d).days <= 365


def get_external_checks(store: CreditStore, case_id: str) -> dict:
    case = store.case(case_id)
    cid = case["customer_id"]
    jcic = store.jcic(cid)
    ext = store.external(cid)
    warnings: list[str] = []
    if jcic.get("overdue_12m"):
        warnings.append(f"企業近 12 個月有逾期 {jcic['overdue_12m']} 次（模擬聯徵）")
    if jcic.get("bounced_checks_12m"):
        warnings.append(f"企業近 12 個月有退票 {jcic['bounced_checks_12m']} 張（模擬聯徵）")
    rp = jcic.get("responsible_person") or {}
    if rp.get("overdue_12m") or rp.get("bounced_checks_12m"):
        warnings.append(f"負責人近 12 個月逾期 {rp.get('overdue_12m', 0)} 次、退票 {rp.get('bounced_checks_12m', 0)} 張："
                        f"{rp.get('note', '')}")
    if (jcic.get("inquiries_3m") or 0) >= 3:
        warnings.append(f"近 3 個月被查詢 {jcic['inquiries_3m']} 次，可能同時向多家銀行申貸")
    for s in ext.get("lawsuits") or []:
        if s.get("status") not in ("已和解", "已結案", "勝訴確定"):
            warnings.append(f"有進行中的訴訟：{s.get('type')}（{s.get('date')}，金額 {s.get('amount'):,} 元）")
    for p in ext.get("penalties") or []:
        if _within_12m(p.get("date", ""), store.as_of):
            warnings.append(f"近 12 個月有{p.get('kind')}裁罰（{p.get('date')}，{p.get('amount'):,} 元）")
    for n in ext.get("news") or []:
        if n.get("tone") == "negative":
            warnings.append(f"負面新聞：{n.get('title')}（{n.get('date')}）")
    stop = bool(jcic.get("rejected_account"))
    return {
        "case_id": case_id, "customer_id": cid, "jcic": jcic,
        "registry_changes": ext.get("registry_changes") or [], "lawsuits": ext.get("lawsuits") or [],
        "penalties": ext.get("penalties") or [], "news": ext.get("news") or [],
        "warnings": warnings, "stop": stop,
        "stop_reason": "借戶為拒絕往來戶（模擬聯徵），依徵信規範不能承作" if stop else None,
        "simulated": True,
    }
