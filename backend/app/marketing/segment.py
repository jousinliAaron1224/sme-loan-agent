"""客群建立（F-133，build_segment）：Agent 只給結構化條件，程式驗證欄位與運算子、算人數與輪廓（鐵律 23）。

條件格式：{"field": <FIELDS 的 key>, "op": <運算子>, "value": <值>}；多個條件是「而且」（AND）。
- 數字欄位：eq ne gt gte lt lte between（value＝[lo, hi]，含兩端）
- 文字欄位：eq ne in not_in（value＝字串或字串陣列）
- 清單欄位（td_maturity_months、held_products）：in（有任何一個符合）、not_in（全部都不符合）
欄位值是 None（例如沒有定存的人的 td_maturity_days）→ 任何條件都不符合。
"""
from __future__ import annotations

from collections import Counter
from collections.abc import Iterable
from typing import Any

from .store import MarketingError
from .types import Condition, Segment

NUM_OPS = ("eq", "ne", "gt", "gte", "lt", "lte", "between")
STR_OPS = ("eq", "ne", "in", "not_in")
LIST_OPS = ("in", "not_in")

# key → (中文名稱, 型別 num|str|list, 單位)
FIELDS: dict[str, tuple[str, str, str]] = {
    "age": ("年齡", "num", "歲"),
    "segment": ("客群", "str", ""),
    "aum": ("資產", "num", "元"),
    "cash_ratio": ("現金比例", "num", "ratio"),
    "td_maturity_days": ("定存到期天數", "num", "天"),       # 最近一筆未到期定存距 as_of 幾天
    "td_maturity_months": ("定存到期月", "list", ""),        # ["2027-01", ...]
    "td_amount": ("定存金額", "num", "元"),
    "risk_profile": ("風險屬性", "str", ""),                  # 保守／穩健／積極／未評估
    "kyc_days_left": ("KYC 剩餘天數", "num", "天"),          # 負數＝已過期；未評估＝None
    "held_products": ("持有商品", "list", ""),
    "max_class_ratio": ("單一資產類別最高比例", "num", "ratio"),
    "days_since_activity": ("未往來天數", "num", "天"),
    "advisor_id": ("理專", "str", ""),
}
OP_TEXT = {"eq": "＝", "ne": "≠", "gt": ">", "gte": "≥", "lt": "<", "lte": "≤"}


class SegmentError(MarketingError):
    """客群條件不合法（欄位、運算子、值），訊息回給 Agent 讓它改。"""


def _fmt(value: Any, unit: str) -> str:
    if unit == "ratio":
        return f"{value * 100:g}%"
    if unit == "元":
        return f"{value / 10000:,.0f} 萬" if value >= 10000 else f"{value:,}"
    return f"{value:g}" if isinstance(value, (int, float)) else str(value)


def describe(cond: Condition | dict) -> str:
    """條件 → chip 文字：「年齡 35～64」「定存到期天數 ≤ 60 天」「現金比例 > 40%」。"""
    c = cond if isinstance(cond, Condition) else Condition(**{k: cond[k] for k in ("field", "op", "value")})
    name, kind, unit = FIELDS[c.field]
    u = "" if unit in ("ratio", "元", "") else f" {unit}"
    if c.op == "between":
        return f"{name} {_fmt(c.value[0], unit)}～{_fmt(c.value[1], unit)}{u}"
    if c.op in ("in", "not_in"):
        vals = c.value if isinstance(c.value, list) else [c.value]
        return f"{name}{'是' if c.op == 'in' else '不是'} {'、'.join(map(str, vals))}"
    return f"{name} {OP_TEXT[c.op]} {_fmt(c.value, unit)}{u}"


def _is_num(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def validate_condition(raw: dict | Condition) -> Condition:
    if isinstance(raw, Condition):
        raw = raw.public()
    if not isinstance(raw, dict):
        raise SegmentError("條件要是物件：{field, op, value}")
    field, op, value = raw.get("field"), raw.get("op"), raw.get("value")
    if field not in FIELDS:
        raise SegmentError(f"不支援的欄位「{field}」；可用：{'、'.join(FIELDS)}")
    kind = FIELDS[field][1]
    allowed = NUM_OPS if kind == "num" else STR_OPS if kind == "str" else LIST_OPS
    if op not in allowed:
        raise SegmentError(f"欄位 {field} 不能用運算子「{op}」；可用：{'、'.join(allowed)}")
    if kind == "num":
        if op == "between":
            if not (isinstance(value, (list, tuple)) and len(value) == 2 and all(map(_is_num, value))):
                raise SegmentError(f"{field} between 的值要是 [下限, 上限] 兩個數字")
            if value[0] > value[1]:
                raise SegmentError(f"{field} between 的下限大於上限")
            value = [value[0], value[1]]
        elif not _is_num(value):
            raise SegmentError(f"{field} 的值要是數字")
        if field == "cash_ratio" or field == "max_class_ratio":
            vals = value if isinstance(value, list) else [value]
            if any(v < 0 or v > 1 for v in vals):
                raise SegmentError(f"{field} 是 0～1 的比例（40% 請寫 0.4）")
    else:
        if op in ("in", "not_in"):
            if isinstance(value, str):
                value = [value]
            if not (isinstance(value, (list, tuple)) and value and all(isinstance(v, str) for v in value)):
                raise SegmentError(f"{field} {op} 的值要是字串陣列")
            value = list(value)
        elif not isinstance(value, str):
            raise SegmentError(f"{field} 的值要是字串")
    cond = Condition(field=field, op=op, value=value)
    cond.label = describe(cond)
    return cond


def validate_conditions(conds: Iterable[dict | Condition] | None) -> list[Condition]:
    out = [validate_condition(c) for c in (conds or [])]
    if len(out) > 12:
        raise SegmentError("條件最多 12 個")
    return out


def match(facts: dict, cond: Condition) -> bool:
    v = facts.get(cond.field)
    if v is None:
        return False
    op, value = cond.op, cond.value
    if FIELDS[cond.field][1] == "list":
        hit = bool(set(v) & set(value))
        return hit if op == "in" else not hit
    if op == "eq":
        return v == value
    if op == "ne":
        return v != value
    if op == "gt":
        return v > value
    if op == "gte":
        return v >= value
    if op == "lt":
        return v < value
    if op == "lte":
        return v <= value
    if op == "between":
        return value[0] <= v <= value[1]
    if op == "in":
        return v in value
    if op == "not_in":
        return v not in value
    raise SegmentError(f"不支援的運算子 {op}")


def matching_ids(store, conds: list[Condition]) -> list[str]:
    return [c["customer_id"] for c in store.customers()
            if all(match(store.facts(c["customer_id"]), k) for k in conds)]


def _bucket(value: float, buckets: list) -> str:
    for lo, hi, label in buckets:
        if lo <= value <= hi:
            return label
    return buckets[-1][2]


def profile_of(store, ids: list[str]) -> dict[str, list[dict]]:
    """輪廓：年齡、資產、風險屬性、客群、理專分布（前端畫小長條圖）。"""
    pol = store.policy
    custs = [store.customer(i) for i in ids]
    age_b, aum_b = pol["age_buckets"], pol["aum_buckets"]

    def rows(counter: Counter, order: list[str], labels: dict[str, str] | None = None) -> list[dict]:
        return [{"key": k, "label": (labels or {}).get(k, k), "count": counter.get(k, 0)} for k in order]

    age = Counter(_bucket(c["age"], age_b) for c in custs)
    aum = Counter(_bucket(c["aum"], aum_b) for c in custs)
    risk = Counter(c["risk_profile"] or "未評估" for c in custs)
    seg = Counter(c["segment"] for c in custs)
    adv = Counter(c["advisor_id"] for c in custs)
    seg_names = {s["segment_id"]: s["name"] for s in store.segments()}
    adv_names = {a["advisor_id"]: a["name"] for a in store.advisors()}
    return {
        "age": rows(age, [b[2] for b in age_b]),
        "aum": rows(aum, [b[2] for b in aum_b]),
        "risk_profile": rows(risk, ["保守", "穩健", "積極", "未評估"]),
        "segment": [r for r in rows(seg, sorted(seg_names), seg_names) if r["count"]],
        "advisor": rows(adv, sorted(adv_names), adv_names),
    }


def build_segment(store, conds: Iterable[dict | Condition] | None) -> Segment:
    """驗證條件 → 符合的客戶 ID（依資料順序：W001～W010 在前）、人數、輪廓。沒有條件＝全部客戶。"""
    conditions = validate_conditions(conds)
    ids = matching_ids(store, conditions)
    return Segment(conditions=conditions, count=len(ids), customer_ids=ids, profile=profile_of(store, ids))
