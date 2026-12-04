"""健檢與共用計算：PRR、歷史績效指標、組合報酬、客戶現況健檢（F-21）。

公式（README 第 11 節／計畫第 4 節）：
- 年化報酬＝(Π(1+r))^(12/n)−1（幾何）
- 年化波動＝月報酬樣本標準差×√12
- 最大回撤＝淨值從前高的最大跌幅（負數或 0）
- 最差 12 個月＝滾動 12 個月累積報酬的最小值（不足 12 個月為 None）
- PRR＝有 RR 的商品依權重（在有 RR 的部分重新正規化）加權平均，非整數無條件進位
"""
from __future__ import annotations

import math
from collections.abc import Iterable, Mapping
from datetime import date
from typing import Any

from .store import DEPOSIT_ID, WealthError, WealthStore

WEIGHT_TOL = 1e-6   # 權重加總容差
CEIL_TOL = 1e-9     # 無條件進位的浮點容差：2.0000000001 視為 2


# ---------------------------------------------------------------- 小工具
def ceil_tol(x: float) -> int:
    """無條件進位，但吃掉浮點誤差（2.0000000001→2、3.5→4、2.4→3）。"""
    r = round(x)
    if abs(x - r) <= CEIL_TOL:
        return int(r)
    return math.ceil(x)


def rnd(x: float | None, nd: int = 6) -> float | None:
    return None if x is None else round(x, nd)


def to_date(value: str | date) -> date:
    return value if isinstance(value, date) else date.fromisoformat(str(value)[:10])


def age_on(birth_date: str | date, as_of: str | date) -> int:
    b, a = to_date(birth_date), to_date(as_of)
    return a.year - b.year - ((a.month, a.day) < (b.month, b.day))


def months_between(start: str | date, end: str | date) -> int:
    """完整月數（2025-08-01 到 2026-07-31 是 11 個月）。"""
    s, e = to_date(start), to_date(end)
    return (e.year - s.year) * 12 + (e.month - s.month) - (1 if e.day < s.day else 0)


def kyc_status(client: dict, as_of: str | date, policy: dict) -> dict:
    """KYC 是否有效：評估日起 kyc_valid_days 天內，且未超過 expires_on。"""
    kyc = client.get("kyc") or {}
    a = to_date(as_of)
    assessed = kyc.get("assessed_on")
    expires = kyc.get("expires_on")
    days = (a - to_date(assessed)).days if assessed else None
    valid = bool(assessed) and days is not None and days <= int(policy.get("kyc_valid_days", 365))
    if expires:
        valid = valid and a <= to_date(expires)
    return {"risk_profile": kyc.get("risk_profile"), "assessed_on": assessed, "expires_on": expires,
            "days_since_assessed": days, "valid": valid}


def risk_limit(client: dict, policy: dict) -> int:
    profile = (client.get("kyc") or {}).get("risk_profile")
    limits = policy.get("risk_limits") or {}
    if profile not in limits:
        raise WealthError(f"客戶風險屬性「{profile}」沒有對應的 RR 上限")
    return int(limits[profile])


def _lookup(products: Any) -> Mapping[str, dict]:
    """prr() 的 products 可以是 WealthStore、{pid: product} 或商品 list。"""
    if isinstance(products, WealthStore):
        return {p["product_id"]: p for p in products.products()}
    if isinstance(products, Mapping):
        return products
    return {p["product_id"]: p for p in products}


def is_rated(product: dict | None) -> bool:
    """有 RR 的商品才計入 PRR 與 R-W04 分母；存款與 rr=null 不算。"""
    return bool(product) and product.get("asset_class") != "deposit" and product.get("rr") is not None


def check_weights(weights: Mapping[str, float]) -> None:
    if not weights:
        raise WealthError("權重是空的")
    for pid, w in weights.items():
        if w is None or w < 0:
            raise WealthError(f"{pid} 的權重不能是負數或空值")
    total = sum(weights.values())
    if abs(total - 1) > WEIGHT_TOL:
        raise WealthError(f"權重加總必須是 100%，目前是 {total * 100:.4f}%")


# ---------------------------------------------------------------- PRR
def prr(weights: Mapping[str, float], products: Any) -> dict:
    """投資組合風險等級。weights: {product_id: 權重小數}，加總必須 1±1e-6（可含 "deposit"）。"""
    check_weights(weights)
    lookup = _lookup(products)
    rated: dict[str, float] = {}
    excluded: list[str] = []
    for pid, w in weights.items():
        p = lookup.get(pid)
        if pid != DEPOSIT_ID and p is None:
            raise WealthError(f"找不到商品 {pid}")
        if is_rated(p):
            rated[pid] = w
        else:
            excluded.append(pid)
    rated_weight = sum(rated.values())
    if rated_weight <= 0:
        return {"weighted_rr": None, "prr": None, "rated_weight": 0.0, "excluded": excluded}
    weighted = sum(w * float(lookup[pid]["rr"]) for pid, w in rated.items()) / rated_weight
    return {"weighted_rr": rnd(weighted, 6), "prr": ceil_tol(weighted), "rated_weight": rnd(rated_weight, 6),
            "excluded": excluded}


# ---------------------------------------------------------------- 績效
def performance(returns: Iterable[float]) -> dict:
    rs = [float(r) for r in returns]
    n = len(rs)
    if n == 0:
        return {"annual_return": None, "annual_volatility": None, "max_drawdown": None, "worst_12m": None, "months": 0}
    growth = math.prod(1 + r for r in rs)
    annual_return = growth ** (12 / n) - 1 if growth > 0 else -1.0
    if n >= 2:
        mean = sum(rs) / n
        vol = math.sqrt(sum((r - mean) ** 2 for r in rs) / (n - 1)) * math.sqrt(12)
    else:
        vol = 0.0
    nav, peak, mdd = 1.0, 1.0, 0.0
    for r in rs:
        nav *= 1 + r
        peak = max(peak, nav)
        mdd = min(mdd, nav / peak - 1)
    worst = None
    if n >= 12:
        worst = min(math.prod(1 + r for r in rs[i:i + 12]) - 1 for i in range(n - 11))
    return {"annual_return": rnd(annual_return), "annual_volatility": rnd(vol), "max_drawdown": rnd(mdd),
            "worst_12m": rnd(worst), "months": n}


def item_returns(store: WealthStore, pid: str, currency: str = "TWD") -> list[float]:
    if pid == DEPOSIT_ID:
        return store.deposit_returns(currency)
    return store.product_returns(pid)


def portfolio_returns(weights: Mapping[str, float], store: WealthStore) -> list[float]:
    """每月再平衡的組合台幣月報酬：Σ 權重×商品報酬（"deposit" 用台幣貨幣市場近似）。"""
    check_weights(weights)
    series = [item_returns(store, pid) for pid in weights]
    ws = list(weights.values())
    return [sum(w * s[t] for w, s in zip(ws, series)) for t in range(len(store.months))]


# ---------------------------------------------------------------- 現況健檢
def group_amounts(rows: list[dict], key: str, total: float) -> list[dict]:
    agg: dict[str, float] = {}
    for row in rows:
        agg[row[key]] = agg.get(row[key], 0) + row["amount_twd"]
    out = [{"key": k, "amount_twd": int(round(v)), "weight": rnd(v / total, 4) if total else 0.0} for k, v in agg.items()]
    return sorted(out, key=lambda x: -x["amount_twd"])


def deferred_fee_pct(product: dict, held_months: int) -> float:
    """後收手續費：每滿 1 年減 1 個百分點，最低 0（WP-009：3%→2%→1%→0%）。"""
    base = float((product.get("fees") or {}).get("deferred_pct") or 0)
    return max(0.0, base - held_months // 12)


def analyze_portfolio(cid: str, store: WealthStore) -> dict:
    """客戶現況健檢：配置、PRR、超出等級商品、集中度、歷史指標、年費用、流動性、存款月數。"""
    client = store.client(cid)
    policy = store.policy
    as_of = store.as_of
    holdings = store.holdings(cid)
    if not holdings:
        raise WealthError(f"客戶 {cid} 沒有任何持有部位")
    total = sum(h["amount_twd"] for h in holdings)
    if total <= 0:
        raise WealthError(f"客戶 {cid} 的持有金額合計是 0")
    limit = risk_limit(client, policy)

    positions: list[dict] = []
    weights: dict[str, float] = {}
    for h in holdings:
        pid = h["product_id"]
        p = None if pid == DEPOSIT_ID else store.product(pid)
        is_dep = p is None or p.get("asset_class") == "deposit"
        held = months_between(h["purchase_date"], as_of) if h.get("purchase_date") else None
        row = {
            "holding_id": h.get("holding_id"), "product_id": pid,
            "name": p["name"] if p else ("定期存款" if h.get("deposit_type") == "time" else "活期存款"),
            "asset_class": p["asset_class"] if p else "deposit",
            "region": p.get("region", "台灣") if p else "台灣",
            "currency": h.get("currency") or (p.get("currency") if p else "TWD"),
            "rr": p.get("rr") if p else None,
            "amount_twd": h["amount_twd"], "cost_twd": h.get("cost_twd"),
            "unrealized_pnl_twd": (h["amount_twd"] - h["cost_twd"]) if h.get("cost_twd") is not None else None,
            "weight": rnd(h["amount_twd"] / total, 4),
            "purchase_date": h.get("purchase_date"), "held_months": held,
            "funding_source": h.get("funding_source"), "is_deposit": is_dep,
            "deposit_type": h.get("deposit_type"), "maturity_date": h.get("maturity_date"),
            "doc_id": p.get("doc_id") if p else None,
        }
        positions.append(row)
        weights[pid] = weights.get(pid, 0) + h["amount_twd"] / total

    prr_info = prr(weights, store)
    over_limit = [{"product_id": r["product_id"], "name": r["name"], "rr": r["rr"], "amount_twd": r["amount_twd"],
                   "weight": r["weight"]} for r in positions if r["rr"] is not None and r["rr"] > limit]

    # 集中度（存款不算）
    max_single = float(policy.get("single_product_max", 0.3))
    max_class = float(policy.get("single_asset_class_max", 0.6))
    invest = [r for r in positions if not r["is_deposit"]]
    by_product = group_amounts(invest, "product_id", total)
    by_class = group_amounts(invest, "asset_class", total)
    concentration = {
        "single_product_max": max_single, "single_asset_class_max": max_class,
        "products_over": [g for g in by_product if g["weight"] > max_single + 1e-9],
        "asset_classes_over": [g for g in by_class if g["weight"] > max_class + 1e-9],
    }

    # 年費用（經理費，按現值估）
    fee_rows, fee_total = [], 0.0
    for r in invest:
        p = store.product(r["product_id"])
        pct = float((p.get("fees") or {}).get("management_pct") or 0)
        fee = r["amount_twd"] * pct / 100
        fee_total += fee
        fee_rows.append({"product_id": r["product_id"], "management_pct": pct, "annual_fee_twd": int(round(fee))})

    # 流動性
    liquidity = []
    for r in positions:
        if r["product_id"] == DEPOSIT_ID:
            liquidity.append({"holding_id": r["holding_id"], "product_id": DEPOSIT_ID, "name": r["name"],
                              "redemption_days": 0, "lockup_months": 0, "maturity_date": r["maturity_date"],
                              "early_redemption_penalty_pct": 0})
            continue
        p = store.product(r["product_id"])
        liq = p.get("liquidity") or {}
        held = r["held_months"] or 0
        liquidity.append({"holding_id": r["holding_id"], "product_id": r["product_id"], "name": r["name"],
                          "redemption_days": liq.get("redemption_days"), "lockup_months": liq.get("lockup_months"),
                          "maturity_months": liq.get("maturity_months"),
                          "early_redemption_penalty_pct": liq.get("early_redemption_penalty_pct"),
                          "deferred_fee_pct_now": deferred_fee_pct(p, held)})

    # 存款與緊急預備金
    deposits = sum(r["amount_twd"] for r in positions if r["is_deposit"])
    expense = client.get("monthly_expense") or 0
    ef_months = deposits / expense if expense else None
    maturing = [{"holding_id": r["holding_id"], "amount_twd": r["amount_twd"], "maturity_date": r["maturity_date"]}
                for r in positions if r["deposit_type"] == "time" and r["maturity_date"]]

    kyc = kyc_status(client, as_of, policy)
    age = age_on(client["birth_date"], as_of) if client.get("birth_date") else None
    hist = performance(portfolio_returns(weights, store))
    return {
        "customer_id": cid, "as_of": as_of, "age": age,
        "is_elderly": age is not None and age >= int(policy.get("elderly_age", 65)),
        "kyc": kyc, "risk_limit": limit,
        "total_amount_twd": total,
        "unrealized_pnl_twd": sum(r["unrealized_pnl_twd"] or 0 for r in positions),
        "positions": positions,
        "allocation": {
            "asset_class": group_amounts(positions, "asset_class", total),
            "region": group_amounts(positions, "region", total),
            "currency": group_amounts(positions, "currency", total),
        },
        "prr": prr_info, "prr_exceeds_limit": prr_info["prr"] is not None and prr_info["prr"] > limit,
        "over_limit_products": over_limit,
        "concentration": concentration,
        "historical": {**hist, "period": f"{store.months[0]}～{store.months[-1]}" if store.months else None,
                       "method": "以目前權重每月再平衡回測（模擬資料）"},
        "annual_fees": {"total_twd": int(round(fee_total)), "pct_of_total": rnd(fee_total / total, 6), "items": fee_rows},
        "liquidity": liquidity,
        "deposits": {"total_twd": deposits, "monthly_expense": expense,
                     "months_of_expense": rnd(ef_months, 2) if ef_months is not None else None,
                     "required_months": policy.get("emergency_fund_months", 6),
                     "enough": ef_months is not None and ef_months >= float(policy.get("emergency_fund_months", 6)),
                     "time_deposits": maturing},
    }
