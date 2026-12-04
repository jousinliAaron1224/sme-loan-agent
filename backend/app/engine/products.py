"""方案比對：只用 products.json 的規則。不使用性別、年齡；年齡資格列為「申請時確認」的條件。"""
from __future__ import annotations

from . import guarantee
from .text import wan


def conditions(p: dict) -> list[str]:
    e = p["eligibility"]
    out = []
    if e.get("is_sme"):
        out.append("符合中小企業認定")
    if e.get("min_years"):
        out.append(f"成立滿 {e['min_years']} 年")
    if e.get("max_years"):
        out.append(f"成立 {e['max_years']} 年內")
    if e.get("owner_age_max"):
        out.append(f"負責人 {e['owner_age_max']} 歲以下")
    if e.get("employees_max"):
        out.append(f"員工 {e['employees_max']} 人以下")
    if e.get("has_collateral"):
        out.append("提供不動產、定存或設備擔保")
    return out


def check(p: dict, profile: dict) -> tuple[bool, list[str]]:
    """(是否符合, 適合的原因)。profile：purpose, amount, years, has_collateral, employees, is_sme。"""
    e, why = p["eligibility"], []
    if profile["purpose"] not in p["purpose"]:
        return False, []
    why.append("資金用途符合")
    if profile["amount"] > p["amount_max"]:
        return False, []
    why.append(f"要借的 {wan(profile['amount'])}在上限 {wan(p['amount_max'])}以內")
    if e.get("is_sme"):
        if not profile.get("is_sme"):
            return False, []
        why.append("你的公司符合中小企業認定")
    years = profile["years"]
    if e.get("min_years") and years < e["min_years"]:
        return False, []
    if e.get("max_years"):
        if years > e["max_years"]:
            return False, []
        why.append(f"成立 {years} 年，在 {e['max_years']} 年內")
    if e.get("employees_max"):
        if (profile.get("employees") or 0) > e["employees_max"]:
            return False, []
        why.append(f"員工 {profile['employees']} 人，符合小規模")
    if e.get("has_collateral"):
        if not profile["has_collateral"]:
            return False, []
        why.append("你有擔保品，利率較低、不用付信保手續費" if not p["sme_guarantee"]["required"] else "你有擔保品")
    elif p["sme_guarantee"]["required"] and not profile["has_collateral"]:
        why.append(f"沒有擔保品也能申請，信保基金保 {p['sme_guarantee']['ratio'] * 10:g} 成")
    return True, why


def match(products: list[dict], profile: dict, limit: int = 3) -> list[dict]:
    out = []
    for p in products:
        ok, why = check(p, profile)
        if not ok:
            continue
        needs_confirm = bool(p["eligibility"].get("owner_age_max"))
        tenor = min(int(profile.get("tenor_months") or 12), p["tenor_months_max"])
        out.append({"code": p["code"], "name": p["name"], "plain_summary": p["plain_summary"],
                    "amount_max": p["amount_max"], "tenor_months_max": p["tenor_months_max"],
                    "rate_range": p["rate_range"], "guarantee_required": p["sme_guarantee"]["required"],
                    "guarantee_ratio": p["sme_guarantee"]["ratio"], "conditions": conditions(p), "why": why,
                    "needs_confirm": needs_confirm,
                    "estimate": guarantee.estimate(p, profile["amount"], tenor)})
    # 有擔保品時擔保方案優先；資格還要另外確認的排後面；其餘依利率下限
    out.sort(key=lambda x: (x["needs_confirm"], x["guarantee_required"] and profile["has_collateral"],
                            x["rate_range"][0]))
    return out[:limit]
