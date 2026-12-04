"""個資遮罩（鐵律 16、T-HN-052）：身分證字號 FAKE-ID-…、統編 FAKE-TAX-… 只留最後 2 碼。

FAKE-ID-F2849301 → FAKE-ID-******01；FAKE-TAX-B010 → FAKE-TAX-**10。
假資料也照樣遮罩（示範做法）；工具回傳、報告、log、稽核紀錄都要先經過 mask_obj。
"""
from __future__ import annotations

import re
from typing import Any

_ID_RE = re.compile(r"(FAKE-(?:ID|TAX)-)([A-Za-z0-9]+)")
# 沒遮罩的完整字串：前綴後面直接接 3 個以上英數字（遮罩過的是接 *）
UNMASKED_RE = re.compile(r"FAKE-(?:ID|TAX)-[A-Za-z0-9]{3,}")


def _mask_one(m: re.Match) -> str:
    prefix, body = m.group(1), m.group(2)
    keep = body[-2:] if len(body) > 2 else ""
    return prefix + "*" * (len(body) - len(keep)) + keep


def mask_ids(text: str) -> str:
    if not isinstance(text, str) or "FAKE-" not in text:
        return text
    return _ID_RE.sub(_mask_one, text)


def mask_obj(obj: Any) -> Any:
    """遞迴遮罩 dict／list／tuple 裡的字串（含 dict 的 key）；回新物件，不改原物件。"""
    if isinstance(obj, str):
        return mask_ids(obj)
    if isinstance(obj, dict):
        return {mask_ids(k) if isinstance(k, str) else k: mask_obj(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [mask_obj(v) for v in obj]
    return obj


def find_unmasked(obj: Any) -> list[str]:
    """回物件裡所有沒遮罩的 FAKE-ID-／FAKE-TAX- 字串（測試與合規檢查用）。"""
    hits: list[str] = []
    if isinstance(obj, str):
        hits += UNMASKED_RE.findall(obj)
    elif isinstance(obj, dict):
        for k, v in obj.items():
            hits += find_unmasked(k) + find_unmasked(v)
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            hits += find_unmasked(v)
    return hits
