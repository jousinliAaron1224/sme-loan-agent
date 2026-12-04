"""名單篩選與漏斗（F-134，screen_audience，README 16.4.2）：純程式，逐層剔除，不經模型（鐵律 23）。

順序（每層只看上一層留下的人）：
  符合客群條件
  − R-MK01 opt_out=true（拒絕行銷）                         剔除，不能加回
  − R-MK02 風險屬性可承受最高 RR < 活動商品 RR               剔除，不能加回（未做風險屬性評估＝0，任何有 RR 的商品都不適合）
  − R-MK03 KYC 已過期（kyc_expiry < as_of；未評估也算沒有有效 KYC） 剔除，不能加回；另列「需先更新 KYC」
  − R-MK05 近 30 天已收到 ≥ max_contacts_30d 次行銷          剔除；可手動加回（要理由）
  ~ R-MK04 高齡（≥ B 的 elderly_age）且商品須加強說明        只留理專通路（不減人）
  ~ R-MK06 marketing_consent=false                           只留理專通路（不減人）
  − R-MK09 單一理專 > max_leads_per_advisor                  超過的排到下一波（依資產由大到小、同額依 ID）
"""
from __future__ import annotations

from .store import MarketingError, mask_name
from .types import MASS_CHANNELS, Excluded, Funnel, FunnelStep, Lead

NON_OVERRIDABLE = ("R-MK01", "R-MK02", "R-MK03")
RULE_LABEL = {
    "R-MK01": "拒絕行銷", "R-MK02": "風險屬性不適合", "R-MK03": "KYC 過期",
    "R-MK04": "高齡＋須加強說明商品：限理專面談", "R-MK05": "近 30 天已行銷 2 次以上",
    "R-MK06": "未同意行銷：限理專聯繫", "R-MK09": "超過理專名單上限：排到下一波",
}


def product_max_rr(store, product_ids: list[str]) -> int | None:
    rrs = [store.product(p).get("rr") for p in product_ids or []]
    rrs = [r for r in rrs if r is not None]
    return max(rrs) if rrs else None


def customer_rr_limit(store, customer: dict) -> int:
    """B 的對照（data/wealth/policy.json risk_limits）；未評估＝0。"""
    profile = customer.get("risk_profile")
    return int(store.policy["risk_limits"].get(profile, 0)) if profile else 0


def kyc_expired(store, customer: dict) -> bool:
    exp = customer.get("kyc_expiry")
    return exp is None or exp < store.as_of


def needs_enhanced_explanation(store, product: dict) -> bool:
    """高齡須加強說明的商品：長天期、閉鎖、提前贖回有損失、結構型（policy_marketing.enhanced_explanation）。"""
    rule = store.policy.get("enhanced_explanation") or {}
    liq = product.get("liquidity") or {}
    return ((liq.get("lockup_months") or 0) >= rule.get("lockup_months_gte", 12)
            or (liq.get("maturity_months") or 0) >= rule.get("maturity_months_gte", 12)
            and product.get("asset_class") != "deposit"
            or (liq.get("early_redemption_penalty_pct") or 0) > rule.get("early_redemption_penalty_gt", 0)
            or product.get("asset_class") in rule.get("asset_classes", []))


def exclusion_rule(store, customer: dict, product_ids: list[str], max_rr: int | None = None) -> tuple[str, str] | None:
    """R-MK01～03（不能加回的三條）：回 (rule_id, 原因) 或 None。"""
    if customer.get("opt_out"):
        return "R-MK01", "客戶已表示拒絕行銷（個資法第 20 條第 2 項）"
    rr = product_max_rr(store, product_ids) if max_rr is None else max_rr
    if rr is not None:
        limit = customer_rr_limit(store, customer)
        if limit < rr:
            prof = customer.get("risk_profile") or "未評估"
            return "R-MK02", f"風險屬性「{prof}」可承受最高 RR{limit}，低於商品 RR{rr}"
    if kyc_expired(store, customer):
        exp = customer.get("kyc_expiry")
        return "R-MK03", f"KYC 已於 {exp} 過期，需先更新" if exp else "沒有有效的 KYC 風險屬性評估"
    return None


def check_add_back(store, customer_id: str, product_ids: list[str], reason: str) -> None:
    """手動加回的關卡（T-HN-097）：R-MK01～03 一律擋；其他要寫理由。不行就丟 MarketingError。"""
    c = store.customer(customer_id)
    hit = exclusion_rule(store, c, product_ids)
    if hit is not None:
        raise MarketingError(f"{customer_id} 因 {hit[0]}（{RULE_LABEL[hit[0]]}）剔除，這條規則不能手動加回：{hit[1]}",
                             "forbidden_add_back")
    if not (reason or "").strip():
        raise MarketingError("手動加回要寫理由", "reason_required")


def _excluded(c: dict, rule_id: str, reason: str) -> Excluded:
    return Excluded(customer_id=c["customer_id"], name=mask_name(c["name"]), advisor_id=c["advisor_id"],
                    rule_id=rule_id, reason=reason, can_add_back=rule_id not in NON_OVERRIDABLE)


def screen_audience(store, customer_ids: list[str], product_ids: list[str] | None = None,
                    channels: list[str] | None = None, overrides: dict[str, str] | None = None) -> Funnel:
    """回 Funnel：steps（每層剩幾人、剔幾人、規則 ID）、最終名單 leads、排到下一波 queued、排除清單、需先更新 KYC。

    overrides＝手動加回 {customer_id: 理由}：只對 R-MK05 有效（R-MK01～03 照擋）。
    channels＝活動通路；每位客戶可用通路＝客戶 channels ∩ 活動通路，再套 R-MK04／R-MK06。
    """
    product_ids = list(product_ids or [])
    camp_channels = list(channels or ["advisor"])
    overrides = overrides or {}
    pol = store.policy
    max_rr = product_max_rr(store, product_ids)
    products = [store.product(p) for p in product_ids]
    enhanced = any(needs_enhanced_explanation(store, p) for p in products)
    elderly_age = int(pol["elderly_age"])
    max_contacts = int(pol.get("max_contacts_30d", 2))
    cap = int(pol.get("max_leads_per_advisor", 40))

    pool = [store.customer(cid) for cid in customer_ids]
    steps = [FunnelStep(rule_id=None, label="符合客群條件", kind="start", removed=0, remaining=len(pool))]
    excluded: list[Excluded] = []
    by_rule: dict[str, int] = {}

    def layer(rule_id: str, test) -> None:
        nonlocal pool
        keep = []
        removed = 0
        for c in pool:
            reason = test(c)
            if reason:
                excluded.append(_excluded(c, rule_id, reason))
                removed += 1
            else:
                keep.append(c)
        pool = keep
        by_rule[rule_id] = removed
        steps.append(FunnelStep(rule_id=rule_id, label=RULE_LABEL[rule_id], kind="exclude",
                                removed=removed, remaining=len(pool)))

    layer("R-MK01", lambda c: "客戶已表示拒絕行銷（個資法第 20 條第 2 項）" if c.get("opt_out") else "")

    def mk02(c: dict) -> str:
        if max_rr is None:
            return ""
        limit = customer_rr_limit(store, c)
        if limit < max_rr:
            return f"風險屬性「{c.get('risk_profile') or '未評估'}」可承受最高 RR{limit}，低於商品 RR{max_rr}"
        return ""
    layer("R-MK02", mk02)

    def mk03(c: dict) -> str:
        if not kyc_expired(store, c):
            return ""
        return f"KYC 已於 {c['kyc_expiry']} 過期，需先更新" if c.get("kyc_expiry") else "沒有有效的 KYC 風險屬性評估"
    layer("R-MK03", mk03)

    def mk05(c: dict) -> str:
        if c["customer_id"] in overrides:
            return ""
        n = store.contacts_within(c["customer_id"])
        return f"近 30 天已收到 {n} 次行銷（上限 {max_contacts - 1} 次）" if n >= max_contacts else ""
    layer("R-MK05", mk05)

    # 通路限縮（不減人）
    leads: list[Lead] = []
    n04 = n06 = 0
    for c in pool:
        allowed = [ch for ch in camp_channels if ch in (c.get("channels") or ["advisor"])]
        if "advisor" not in allowed:
            allowed = ["advisor"] + allowed      # 名單一定派給理專；理專通路永遠可用
        restrictions = []
        if enhanced and c["age"] >= elderly_age:
            restrictions.append("R-MK04")
        if not c.get("marketing_consent", True):
            restrictions.append("R-MK06")
        if restrictions:
            allowed = [ch for ch in allowed if ch not in MASS_CHANNELS]
        n04 += "R-MK04" in restrictions
        n06 += "R-MK06" in restrictions
        leads.append(Lead(customer_id=c["customer_id"], name=mask_name(c["name"]), segment=c["segment"],
                          advisor_id=c["advisor_id"], age=c["age"], channels=allowed, restrictions=restrictions,
                          added_back=c["customer_id"] in overrides, reason=overrides.get(c["customer_id"], "")))
    by_rule["R-MK04"] = n04
    by_rule["R-MK06"] = n06
    steps.append(FunnelStep(rule_id="R-MK04", label=RULE_LABEL["R-MK04"], kind="restrict", removed=n04,
                            remaining=len(leads)))
    steps.append(FunnelStep(rule_id="R-MK06", label=RULE_LABEL["R-MK06"], kind="restrict", removed=n06,
                            remaining=len(leads)))

    # R-MK09：每位理專上限，依資產由大到小
    aum = {c["customer_id"]: c["aum"] for c in pool}
    ordered = sorted(leads, key=lambda l: (-aum[l.customer_id], l.customer_id))
    counts: dict[str, int] = {}
    wave1, queued = [], []
    for lead in ordered:
        k = counts.get(lead.advisor_id, 0)
        if k < cap:
            counts[lead.advisor_id] = k + 1
            wave1.append(lead)
        else:
            lead.wave = 2
            queued.append(lead)
    wave1.sort(key=lambda l: l.customer_id)
    queued.sort(key=lambda l: l.customer_id)
    by_rule["R-MK09"] = len(queued)
    steps.append(FunnelStep(rule_id="R-MK09", label=RULE_LABEL["R-MK09"], kind="queue", removed=len(queued),
                            remaining=len(wave1)))

    by_advisor: dict[str, int] = {}
    for l in wave1:
        by_advisor[l.advisor_id] = by_advisor.get(l.advisor_id, 0) + 1
    by_advisor_q: dict[str, int] = {}
    for l in queued:
        by_advisor_q[l.advisor_id] = by_advisor_q.get(l.advisor_id, 0) + 1
    by_channel = {ch: sum(1 for l in wave1 if ch in l.channels) for ch in camp_channels}
    return Funnel(steps=steps, leads=wave1, queued=queued, excluded=excluded,
                  kyc_update=[e for e in excluded if e.rule_id == "R-MK03"],
                  matched=len(customer_ids), final=len(wave1),
                  by_advisor=dict(sorted(by_advisor.items())), by_advisor_queued=dict(sorted(by_advisor_q.items())),
                  by_rule=by_rule, by_channel=by_channel)
