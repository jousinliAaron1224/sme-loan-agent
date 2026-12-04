"""商品篩選（F-22 search_products）：只做條件過濾，不排名、不推薦。"""
from __future__ import annotations

import copy
from collections.abc import Iterable

from .store import WealthStore


def _as_set(value: str | Iterable[str] | None) -> set[str] | None:
    if value is None:
        return None
    if isinstance(value, str):
        return {value}
    return set(value)


def search_products(store: WealthStore, max_rr: int | None = None, asset_classes: Iterable[str] | None = None,
                    currencies: Iterable[str] | None = None, distribution: str | None = None,
                    max_lockup_months: int | None = None, max_maturity_months: int | None = None,
                    max_redemption_days: int | None = None, exclude: Iterable[str] | None = None) -> list[dict]:
    """回符合條件的商品（完整欄位的副本，含 doc_id），依 product_id 排序。

    - max_rr：RR ≤ 上限；沒有 RR 的（美元定存）不受這個條件限制
    - distribution："none" 或 "monthly"
    - max_lockup_months／max_maturity_months：0 表示不閉鎖／無到期日的都算符合
    """
    classes = _as_set(asset_classes)
    ccys = _as_set(currencies)
    excluded = _as_set(exclude) or set()
    out = []
    for p in store.products():
        liq = p.get("liquidity") or {}
        if p["product_id"] in excluded:
            continue
        if max_rr is not None and p.get("rr") is not None and p["rr"] > max_rr:
            continue
        if classes is not None and p.get("asset_class") not in classes:
            continue
        if ccys is not None and p.get("currency") not in ccys:
            continue
        if distribution is not None and (p.get("distribution") or {}).get("frequency") != distribution:
            continue
        if max_lockup_months is not None and (liq.get("lockup_months") or 0) > max_lockup_months:
            continue
        if max_maturity_months is not None and (liq.get("maturity_months") or 0) > max_maturity_months:
            continue
        if max_redemption_days is not None and (liq.get("redemption_days") or 0) > max_redemption_days:
            continue
        out.append(copy.deepcopy(p))
    return sorted(out, key=lambda p: p["product_id"])
