"""逐字稿個資遮罩（鐵律 27、T-HN-123）：身分證字號、帳號、卡號、電話一律遮罩後才顯示與儲存。

- FAKE-ID-A223456781 → FAKE-ID-********81（同流程 A 的 credit/masking：留最後 2 碼）
- FAKE-ACCT-0123456789012 → FAKE-ACCT-*********9012；FAKE-CARD-… 同樣留最後 4 碼
- 真實格式的身分證字號（A123456789）、10～16 位數字、手機號碼也遮罩（假資料不會出現，保險用）
store 只有規則引擎看得到原文（R-QA06 要偵測「唸出完整號碼」）；其他地方拿到的都是遮罩後的文字。
"""
from __future__ import annotations

import re
from typing import Any

from ..credit.masking import mask_ids

_ACCT_RE = re.compile(r"(FAKE-(?:ACCT|CARD)-)([A-Za-z0-9]+)")
_TW_ID_RE = re.compile(r"(?<![A-Za-z0-9-])([A-Z])([12]\d{7})(\d{1})(?!\d)")
_PHONE_RE = re.compile(r"(?<!\d)(09\d{2})[- ]?(\d{3})[- ]?(\d{3})(?!\d)")
_LONG_DIGITS_RE = re.compile(r"(?<![\d*-])(\d{6,12})(\d{4})(?!\d)")
UNMASKED_RE = re.compile(r"FAKE-(?:ID|TAX|ACCT|CARD)-[A-Za-z0-9]{3,}")


def _keep4(m: re.Match) -> str:
    body = m.group(2)
    keep = body[-4:] if len(body) > 4 else ""
    return m.group(1) + "*" * (len(body) - len(keep)) + keep


def mask_text(text: str) -> str:
    if not isinstance(text, str) or not text:
        return text
    out = mask_ids(text)
    out = _ACCT_RE.sub(_keep4, out)
    out = _TW_ID_RE.sub(lambda m: m.group(1) + "*" * 8 + m.group(3), out)
    out = _PHONE_RE.sub(lambda m: "09**-***-" + m.group(3), out)
    out = _LONG_DIGITS_RE.sub(lambda m: "*" * len(m.group(1)) + m.group(2), out)
    return out


def mask_obj(obj: Any) -> Any:
    if isinstance(obj, str):
        return mask_text(obj)
    if isinstance(obj, dict):
        return {k: mask_obj(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [mask_obj(v) for v in obj]
    return obj


def find_unmasked(obj: Any) -> list[str]:
    """物件裡所有沒遮罩的 FAKE-ID-／FAKE-ACCT-／FAKE-CARD- 字串（測試用）。"""
    if isinstance(obj, str):
        return UNMASKED_RE.findall(obj)
    if isinstance(obj, dict):
        return [h for k, v in obj.items() for h in find_unmasked(k) + find_unmasked(v)]
    if isinstance(obj, (list, tuple)):
        return [h for v in obj for h in find_unmasked(v)]
    return []
