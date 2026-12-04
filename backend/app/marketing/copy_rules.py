"""行銷文案的流程 D 專屬規則（README 16.4.4）：純程式，不經模型。C 的 R-CP01～15 由呼叫端另跑 run_ad_rules。

- R-MK10：簡訊、LINE、EDM 要有拒絕行銷方式（opt_out_text 或 opt_out_keywords 任一）與本行名稱 → 沒有就 BLOCK
- R-MK11：大眾通路點名特定基金（貨架商品全名或 WP-xxx）又附報酬數字（%、年化、報酬率、配息率、殖利率）→ BLOCK
- SMS_LENGTH：簡訊超過 sms_max_chars（70）字 → BLOCK（「錯誤」；字數＝Python len）
回傳格式同 C 的 RuleResult：{"rule_id", "severity", "message", "evidence", "basis", "page", "quote"}；沒問題回 []。
"""
from __future__ import annotations

import re

from .types import MASS_CHANNELS


def _r(rule_id: str, message: str, quote: str = "", evidence: dict | None = None, basis: list[str] | None = None) -> dict:
    return {"rule_id": rule_id, "severity": "BLOCK", "message": message, "evidence": evidence or {},
            "basis": basis or [], "page": 1, "quote": quote}


def check_copy(channel: str, text: str, policy: dict, products: list[dict] | None = None) -> list[dict]:
    """policy＝store.policy（policy_marketing＋B 的設定）；products＝貨架（store.products()）。"""
    out: list[dict] = []
    text = text or ""
    if channel == "sms":
        limit = int(policy.get("sms_max_chars", 70))
        if len(text) > limit:
            out.append(_r("SMS_LENGTH", f"簡訊 {len(text)} 字，超過 {limit} 字上限", text[-10:],
                          {"chars": len(text), "limit": limit}))
    if channel not in MASS_CHANNELS:
        return out
    bank = policy.get("bank_name", "示範銀行")
    # 第五份 F-345：文案內文寫「本行」也算有本行名稱（policy 的 bank_aliases）；規則本身照舊
    names = [bank, *(policy.get("bank_aliases") or [])]
    has_bank = any(n and n in text for n in names)
    opt_text = (policy.get("opt_out_text") or {}).get(channel, "")
    keywords = list(policy.get("opt_out_keywords") or [])
    has_opt = bool(opt_text and opt_text in text) or any(k in text for k in keywords)
    missing = []
    if not has_opt:
        missing.append(f"拒絕行銷方式（例如「{opt_text}」）" if opt_text else "拒絕行銷方式")
    if not has_bank:
        missing.append(f"本行名稱「{(policy.get('bank_aliases') or [bank])[0]}」")
    if missing:
        out.append(_r("R-MK10", "缺少" + "、".join(missing) + "（個資法第 20 條第 3 項：首次行銷要提供拒絕方式）",
                      text.strip().splitlines()[-1] if text.strip() else "",
                      {"has_opt_out": has_opt, "has_bank_name": has_bank, "opt_out_text": opt_text}))
    named = []
    for p in products or []:
        if p.get("name") and p["name"] in text:
            named.append(p["name"])
    named += re.findall(r"WP-\d{3}", text)
    if named:
        for pat in policy.get("return_patterns") or [r"\d+(\.\d+)?\s*[%％]"]:
            m = re.search(pat, text)
            if m:
                out.append(_r("R-MK11", "大眾通路文案不能點名特定基金又附報酬數字；改成邀約面談或介紹主題",
                              m.group(0), {"products": sorted(set(named)), "matched": m.group(0)}))
                break
    return out
