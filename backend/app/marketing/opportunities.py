"""商機建議（F-132，suggest_opportunities，README 16.4.1）：純程式，固定規則算人數，數字由程式帶入句子。

參數在 policy_marketing.json 的 opportunity_rules（工程預設）；日期以資料 as_of 為準。
- OP-01 定存到期轉配置：未來 N(60) 天內有定存到期（td_maturity_days 1～60）且現金比例 > 40%
- OP-02 KYC 即將到期：KYC 0～30 天內到期（kyc_days_left 0～30；已過期的不算）；不推商品
- OP-03 配置偏離：單一投資類資產（債、股、多重資產、商品、結構型）佔資產 > 60%（max_class_ratio）
- OP-04 新商品上架：new_listings 中 listed_on 在 as_of 前 90 天內的商品，風險屬性可承受（risk_limits ≥ RR）且 KYC 有效的客戶
- OP-05 沉睡客戶：180 天以上沒有交易也沒有行銷接觸（days_since_activity ≥ 180）
"""
from __future__ import annotations

from datetime import date

from .screening import customer_rr_limit, kyc_expired
from .segment import matching_ids, validate_conditions
from .types import Opportunity


def _wan(x: float) -> str:
    return f"{x / 1e8:,.2f} 億元" if x >= 1e8 else f"{x / 1e4:,.0f} 萬元"


def op01(store) -> Opportunity:
    r = store.policy["opportunity_rules"]["OP-01"]
    conds = validate_conditions([{"field": "td_maturity_days", "op": "between", "value": [1, r["td_within_days"]]},
                                 {"field": "cash_ratio", "op": "gt", "value": r["cash_ratio_gt"]}])
    ids = matching_ids(store, conds)
    td_total = sum(store.facts(i)["td_amount"] for i in ids)
    pids = list(r.get("product_ids") or [])
    names = "、".join(store.product(p)["name"] for p in pids)
    return Opportunity(
        op_id="OP-01", title="定存到期轉配置", count=len(ids), purpose="reallocate", product_ids=pids,
        reason=(f"未來 {r['td_within_days']} 天內有定存到期、現金比例超過 {r['cash_ratio_gt'] * 100:g}% 的客戶有 "
                f"{len(ids)} 位，定存合計約 {_wan(td_total)}" + (f"；可搭配{names}" if names else "")),
        conditions=conds, tag=r.get("tag", ""), stats={"td_total": td_total})


def op02(store) -> Opportunity:
    r = store.policy["opportunity_rules"]["OP-02"]
    conds = validate_conditions([{"field": "kyc_days_left", "op": "between", "value": [0, r["kyc_within_days"]]}])
    ids = matching_ids(store, conds)
    return Opportunity(
        op_id="OP-02", title="KYC 即將到期", count=len(ids), purpose="kyc_update", product_ids=[],
        reason=f"{r['kyc_within_days']} 天內 KYC 到期的客戶有 {len(ids)} 位；活動目的是邀約更新 KYC，不推商品",
        conditions=conds, tag=r.get("tag", ""))


def op03(store) -> Opportunity:
    r = store.policy["opportunity_rules"]["OP-03"]
    conds = validate_conditions([{"field": "max_class_ratio", "op": "gt", "value": r["single_class_gt"]}])
    ids = matching_ids(store, conds)
    return Opportunity(
        op_id="OP-03", title="配置偏離・邀約健診", count=len(ids), purpose="checkup", product_ids=[],
        reason=f"單一資產類別超過 {r['single_class_gt'] * 100:g}% 的客戶有 {len(ids)} 位，適合邀約資產健診",
        conditions=conds, tag=r.get("tag", ""))


def new_listings(store) -> list[dict]:
    r = store.policy["opportunity_rules"]["OP-04"]
    a = store.as_of_date
    return [x for x in store.policy.get("new_listings", [])
            if 0 <= (a - date.fromisoformat(x["listed_on"])).days <= r["listed_within_days"]]


def op04(store) -> Opportunity | None:
    r = store.policy["opportunity_rules"]["OP-04"]
    listings = new_listings(store)
    if not listings:
        return None
    pid = listings[0]["product_id"]
    p = store.product(pid)
    rr = p.get("rr") or 0
    ids = [c["customer_id"] for c in store.customers()
           if customer_rr_limit(store, c) >= rr and not kyc_expired(store, c)]
    profiles = [k for k, v in store.policy["risk_limits"].items() if int(v) >= rr]
    conds = validate_conditions([{"field": "risk_profile", "op": "in", "value": profiles},
                                 {"field": "kyc_days_left", "op": "gte", "value": 0}])
    return Opportunity(
        op_id="OP-04", title=f"新商品上架：{p['name']}", count=len(ids), purpose="new_product", product_ids=[pid],
        reason=(f"{p['name']}（RR{rr}）於 {listings[0]['listed_on']} 上架，風險屬性適合且 KYC 有效的客戶有 "
                f"{len(ids)} 位"),
        conditions=conds, tag=r.get("tag", ""), stats={"listed_on": listings[0]["listed_on"], "rr": rr})


def op05(store) -> Opportunity:
    r = store.policy["opportunity_rules"]["OP-05"]
    conds = validate_conditions([{"field": "days_since_activity", "op": "gte", "value": r["inactive_days"]}])
    ids = matching_ids(store, conds)
    return Opportunity(
        op_id="OP-05", title="沉睡客戶喚醒", count=len(ids), purpose="reactivate", product_ids=[],
        reason=f"{r['inactive_days']} 天以上沒有交易也沒有行銷接觸的客戶有 {len(ids)} 位",
        conditions=conds, tag=r.get("tag", ""))


def suggest_opportunities(store, limit: int = 5) -> list[Opportunity]:
    """依 OP-01～OP-05 固定順序回人數 > 0 的商機卡（最多 limit 張）。"""
    ops = [op01(store), op02(store), op03(store), op04(store), op05(store)]
    return [o for o in ops if o is not None and o.count > 0][:limit]
