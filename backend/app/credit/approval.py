"""核決層級（R-C11，依據 KB-CR-04 核決權限表；示範內規）。

policy["approval_tiers"] 依序比對，第一個符合的就是層級：
amount ≤ max_amount（「以下」含本數；None＝不限）、secured 相同（None＝不分擔保）、rating ≤ max_rating。
都不符合 → policy["approval_default_level"]（總行授信審議委員會）。
只有信保或保證人的案件算無擔保（secured 只看 case.secured）。
"""
from __future__ import annotations

DEFAULT_LEVEL = "總行授信審議委員會"


def level_names(policy: dict) -> list[str]:
    names = [t["level"] for t in policy.get("approval_tiers") or []]
    names.append(policy.get("approval_default_level") or DEFAULT_LEVEL)
    return list(dict.fromkeys(names))


def approval_level(policy: dict, amount: int, secured: bool, rating: int) -> str:
    for t in policy.get("approval_tiers") or []:
        if t.get("max_amount") is not None and amount > t["max_amount"]:
            continue
        if t.get("secured") is not None and bool(t["secured"]) != bool(secured):
            continue
        if rating is not None and t.get("max_rating") is not None and int(rating) > int(t["max_rating"]):
            continue
        return t["level"]
    return policy.get("approval_default_level") or DEFAULT_LEVEL
