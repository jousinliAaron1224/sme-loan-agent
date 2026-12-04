"""F-269／鐵律 36：客戶輸入先遮罩再處理（送進模型、寫 log、存留言單之前）。

遮罩：身分證字號、信用卡號（16 位）、帳號（11～16 位數字，或「帳號」後面的 6 位以上數字）、密碼（「密碼是 xxx」）。
手機號碼（09 開頭 10 碼）不算帳號，不遮（留言單要用）。
"""
from __future__ import annotations

import re

REMINDER = "為了你的安全，請不要在這裡輸入身分證字號、帳號或密碼。"

_RULES: list[tuple[str, re.Pattern, str]] = [
    # 「密碼是 abc123」「密碼：xxx」「password abc123」；「忘記密碼怎麼辦」「密碼是什麼」不遮（後面沒有英數字）
    ("password", re.compile(r"(密碼|password|passwd|pwd|pin碼?)\s*(?:(?:是|為|:|：|=)\s*[^\s，。、,；;]*[A-Za-z0-9][^\s，。、,；;]*"
                            r"|[A-Za-z0-9!@#$%^&*._\-]{4,})", re.I),
     "密碼［已遮罩］"),
    ("national_id", re.compile(r"(?<![A-Za-z0-9])[A-Za-z][1289]\d{8}(?!\d)"), "［已遮罩身分證字號］"),
    ("card", re.compile(r"(?<!\d)\d{4}[- ]?\d{4}[- ]?\d{4}[- ]?\d{4}(?!\d)"), "［已遮罩卡號］"),
    ("account", re.compile(r"(帳號|帳戶|戶號)\s*(是|為|:|：)?\s*\d[\d\- ]{5,}\d"), "帳號［已遮罩］"),
    ("account", re.compile(r"(?<!\d)\d(?:[- ]?\d){10,15}(?!\d)"), "［已遮罩帳號］"),
]


def mask(text: str) -> tuple[str, list[str]]:
    """回傳（遮罩後的文字, 命中的種類）。"""
    hits: list[str] = []
    out = text or ""
    for kind, pattern, repl in _RULES:
        out, n = pattern.subn(repl, out)
        if n and kind not in hits:
            hits.append(kind)
    return out, hits


def mask_text(text: str) -> str:
    return mask(text)[0]
