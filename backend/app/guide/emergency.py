"""F-267 緊急狀況先處理：程式比對 data/public/emergency_rules.json，不經模型。"""
from __future__ import annotations

from . import data


def check(text: str) -> dict | None:
    """命中就回 emergency_card 事件，沒命中回 None。段落依規則順序組合、同一段只出現一次。"""
    raw = data.emergency_rules()
    hit_ids: list[str] = []
    lines: list[str] = []
    sections: list[dict] = []
    for rule in raw.get("rules") or []:
        if any(p.search(text or "") for p in rule["_re"]):
            hit_ids.append(rule["id"])
            sections.append({"rule_id": rule["id"], "title": rule.get("name", ""),
                             "lines": [l for l in rule.get("lines") or [] if l not in lines]})
            for line in rule.get("lines") or []:
                if line not in lines:
                    lines.append(line)
    if not hit_ids:
        return None
    return {"type": "emergency_card", "title": raw.get("title") or "先處理緊急狀況", "rule_ids": hit_ids,
            "sections": [s for s in sections if s["lines"]], "lines": lines}
