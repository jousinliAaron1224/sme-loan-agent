"""配置方案（F-22 build_allocation）：檢查權重、算金額、PRR、歷史指標、年費用、流動性、配置。

不存狀態：plan_id 由主對話給。回傳的 items／sells／funding_sources／remaining_deposits_twd
可以直接放進 check_compliance 的 ci["plan"]（計畫第 5 節）。

推斷規則（工程預設）：
- action：客戶現在持有這檔 → "keep"，否則 "new"；呼叫端可在 list 形式的 weights 裡自己指定 action。
- sells：現有基金部位在方案裡變少或不見的部分，同一檔有多筆時先賣最早買的。
- 存款：方案裡的 "deposit" 項目加上 total_amount 小於現有資產時沒放進方案的差額，視為留在存款；
  用掉的存款先算定存（最早到期的先用，資金來源記 time_deposit_matured），再算活存。
"""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from .analytics import (group_amounts, rnd, age_on, check_weights, deferred_fee_pct, is_rated, months_between,
                        performance, portfolio_returns, prr, risk_limit)
from .store import DEPOSIT_ID, WealthError, WealthStore


def normalize_weights(weights: Any) -> tuple[dict[str, float], dict[str, str]]:
    """weights 可以是 {pid: w} 或 [{"product_id", "weight", "action"?}]；回 (權重, 指定的 action)。"""
    out: dict[str, float] = {}
    actions: dict[str, str] = {}
    if isinstance(weights, Mapping):
        items = [{"product_id": k, "weight": v} for k, v in weights.items()]
    elif isinstance(weights, list):
        items = weights
    else:
        raise WealthError("weights 要是 {商品代號: 權重} 或 [{product_id, weight}] 清單")
    for it in items:
        pid = it.get("product_id")
        w = it.get("weight")
        if not pid or w is None:
            raise WealthError("每一項都要有 product_id 與 weight")
        w = float(w)
        if w > 1 + 1e-9:
            raise WealthError(f"{pid} 的權重 {w} 大於 1；權重請用小數（20% 寫 0.2）")
        out[pid] = out.get(pid, 0.0) + w
        if it.get("action"):
            actions[pid] = it["action"]
    return out, actions


def split_amounts(weights: dict[str, float], total: int) -> dict[str, int]:
    """權重×總額取整數元，四捨五入差額補在最大的一項，確保加總等於總額。"""
    amounts = {pid: int(round(w * total)) for pid, w in weights.items()}
    diff = total - sum(amounts.values())
    if diff:
        biggest = max(amounts, key=lambda k: amounts[k])
        amounts[biggest] += diff
    return amounts


def build_allocation(store: WealthStore, client: dict | str, name: str, weights: Any, total_amount: float) -> dict:
    client = store.client(client) if isinstance(client, str) else client
    cid = client["customer_id"]
    policy = store.policy
    as_of = store.as_of
    total = int(round(total_amount or 0))
    if total <= 0:
        raise WealthError("total_amount 必須大於 0（新台幣元）")
    w, explicit_actions = normalize_weights(weights)
    check_weights(w)
    for pid in w:
        if pid != DEPOSIT_ID:
            store.product(pid)
    amounts = split_amounts(w, total)
    limit = risk_limit(client, policy)

    holdings = store.holdings(cid)
    held_amount: dict[str, int] = {}
    for h in holdings:
        held_amount[h["product_id"]] = held_amount.get(h["product_id"], 0) + h["amount_twd"]

    items = []
    fee_total = sub_total = 0.0
    for pid, weight in w.items():
        amt = amounts[pid]
        if pid == DEPOSIT_ID:
            items.append({"product_id": DEPOSIT_ID, "name": "存款", "weight": rnd(weight, 6), "amount_twd": amt,
                          "action": "keep", "rr": None, "asset_class": "deposit", "region": "台灣", "currency": "TWD",
                          "doc_id": None, "annual_fee_twd": 0, "subscription_fee_twd": 0})
            continue
        p = store.product(pid)
        fees = p.get("fees") or {}
        liq = p.get("liquidity") or {}
        dist = p.get("distribution") or {}
        annual_fee = amt * float(fees.get("management_pct") or 0) / 100
        action = explicit_actions.get(pid) or ("keep" if held_amount.get(pid) else "new")
        # 保留部分不收申購手續費；加碼的部分才收
        new_money = amt if action == "new" else max(0, amt - held_amount.get(pid, 0))
        sub_fee = new_money * float(fees.get("subscription_pct") or 0) / 100
        fee_total += annual_fee
        sub_total += sub_fee
        items.append({
            "product_id": pid, "name": p["name"], "weight": rnd(weight, 6), "amount_twd": amt, "action": action,
            "rr": p.get("rr"), "asset_class": p.get("asset_class"), "region": p.get("region"),
            "currency": p.get("currency"), "doc_id": p.get("doc_id"),
            "management_pct": fees.get("management_pct"), "subscription_pct": fees.get("subscription_pct"),
            "deferred_pct": fees.get("deferred_pct"),
            "annual_fee_twd": int(round(annual_fee)), "subscription_fee_twd": int(round(sub_fee)),
            "distribution": dist.get("frequency"), "may_pay_from_capital": bool(dist.get("may_pay_from_capital")),
            "redemption_days": liq.get("redemption_days"), "lockup_months": liq.get("lockup_months"),
            "maturity_months": liq.get("maturity_months"),
            "early_redemption_penalty_pct": liq.get("early_redemption_penalty_pct"),
            "principal_protected": bool(p.get("principal_protected")),
        })

    prr_info = prr(w, store)
    rated_w = sum(weight for pid, weight in w.items() if pid != DEPOSIT_ID and is_rated(store.product(pid)))
    in_range_w = sum(weight for pid, weight in w.items()
                     if pid != DEPOSIT_ID and is_rated(store.product(pid)) and store.product(pid)["rr"] <= limit)
    in_range_ratio = in_range_w / rated_w if rated_w > 0 else None

    # 賣出（現有基金部位變少的部分）
    sells = []
    for pid in sorted({h["product_id"] for h in holdings if h["product_id"] != DEPOSIT_ID}):
        to_sell = held_amount[pid] - amounts.get(pid, 0)
        for h in sorted((h for h in holdings if h["product_id"] == pid), key=lambda h: h.get("purchase_date") or ""):
            if to_sell <= 0:
                break
            amt = min(h["amount_twd"], to_sell)
            to_sell -= amt
            held = months_between(h["purchase_date"], as_of) if h.get("purchase_date") else None
            sells.append({"holding_id": h.get("holding_id"), "product_id": pid, "amount_twd": amt,
                          "purchase_date": h.get("purchase_date"), "held_months": held,
                          "deferred_fee_pct": deferred_fee_pct(store.product(pid), held or 0),
                          "funding_source": h.get("funding_source")})

    # 存款與資金來源
    current_total = sum(h["amount_twd"] for h in holdings)
    deposit_rows = [h for h in holdings if h["product_id"] == DEPOSIT_ID]
    current_deposits = sum(h["amount_twd"] for h in deposit_rows)
    remaining_deposits = amounts.get(DEPOSIT_ID, 0) + max(0, current_total - total)
    to_use = max(0, current_deposits - remaining_deposits)
    deposits_used = []
    order = sorted(deposit_rows, key=lambda h: (h.get("deposit_type") != "time", h.get("maturity_date") or "9999"))
    for h in order:
        if to_use <= 0:
            break
        amt = min(h["amount_twd"], to_use)
        to_use -= amt
        source = "time_deposit_matured" if h.get("deposit_type") == "time" else (h.get("funding_source") or "other")
        deposits_used.append({"holding_id": h.get("holding_id"), "deposit_type": h.get("deposit_type"),
                              "amount_twd": amt, "maturity_date": h.get("maturity_date"), "funding_source": source})
    funding_sources = sorted({d["funding_source"] for d in deposits_used}
                             | {s["funding_source"] for s in sells if s.get("funding_source")})

    allocation_rows = [{"product_id": it["product_id"], "asset_class": it["asset_class"], "region": it["region"],
                        "currency": it["currency"], "amount_twd": it["amount_twd"]} for it in items]
    hist = performance(portfolio_returns(w, store))
    max_single = max((it["weight"] for it in items if it["product_id"] != DEPOSIT_ID), default=0.0)
    class_groups = group_amounts([r for r in allocation_rows if r["asset_class"] != "deposit"], "asset_class", total)
    age = age_on(client["birth_date"], as_of) if client.get("birth_date") else None
    return {
        "name": name, "customer_id": cid, "as_of": as_of, "age": age, "total_amount": total,
        "risk_limit": limit,
        "items": items,
        "prr": prr_info, "prr_within_limit": prr_info["prr"] is None or prr_info["prr"] <= limit,
        "in_range_ratio": rnd(in_range_ratio, 6),
        "allocation": {
            "asset_class": group_amounts(allocation_rows, "asset_class", total),
            "region": group_amounts(allocation_rows, "region", total),
            "currency": group_amounts(allocation_rows, "currency", total),
        },
        "max_single_product_weight": max_single,
        "max_asset_class_weight": max((g["weight"] for g in class_groups), default=0.0),
        "metrics": {**hist, "period": f"{store.months[0]}～{store.months[-1]}" if store.months else None,
                    "method": "以方案權重每月再平衡回測（模擬資料）"},
        "annual_fee_twd": int(round(fee_total)), "annual_fee_pct": rnd(fee_total / total, 6),
        "subscription_fee_twd": int(round(sub_total)),
        "liquidity": [{k: it.get(k) for k in ("product_id", "redemption_days", "lockup_months", "maturity_months",
                                               "early_redemption_penalty_pct")} for it in items],
        "sells": sells,
        "deposits_used": deposits_used,
        "funding_sources": funding_sources,
        "remaining_deposits_twd": remaining_deposits,
    }
