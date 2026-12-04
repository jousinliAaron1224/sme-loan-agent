"""F-349 共用顯示過濾（README 21.0／第五份 4.2）：資料不改，只在送到畫面的文字上過濾「示範／模擬／虛構／黑客松」。

和前端 frontend/src/lib/displayText.ts 是同一份規則（改一邊要改另一邊；T-HN-239 兩邊跑同一組案例）。
- display_name(名稱)：「王建民（虛構）」→「王建民」、「示範銀行」→「本行」、「示範全球…基金」→「全球…基金」
- display_text(句子)：同上，另外拿掉「・示範模式模擬」「（模擬資料）」這類括號說明
- display_body(正文)：整行隱藏「模擬資料」「示範資料」「本文件為黑客松示範用…」，其他行照 display_text
資料檔裡的 is_mock、FAKE- 前綴、「虛構」標記都不動；稽核與 log 照原文記。
"""
from __future__ import annotations

import re

INLINE: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"本文件為黑客松[^。\n]*。?"), ""),
    (re.compile(r"(?:示範銀行|本行)模擬資料"), "本行資料"),
    (re.compile(r"模擬聯徵"), "聯徵"),
    (re.compile(r"模擬資料與假設情境"), "假設情境"),
    (re.compile(r"模擬歷史資料"), "歷史資料"),
    (re.compile(r"為模擬資料、非保證"), "為試算結果、非保證"),
    (re.compile(r"[・\s]*示範模式模擬"), ""),
    (re.compile(r"[・\s]*示範模式"), ""),
    (re.compile(r"[（(]\s*模擬資料\s*[（(]?\s*虛構\s*[)）]?\s*[)）]"), ""),
    (re.compile(r"模擬資料\s*[（(]\s*虛構\s*[)）]"), ""),
    (re.compile(r"[（(]\s*(?:虛構|模擬|示範|模擬資料|示範資料|虛構資料)\s*[)）]"), ""),
    (re.compile(r"虛構示範值"), "參考值"),
    (re.compile(r"示範用"), "內部參考用"),
    (re.compile(r"示範門檻"), "內部門檻"),
    (re.compile(r"示範銀行"), "本行"),
    (re.compile(r"示範"), ""),
    (re.compile(r"\bR-(?:W|C|CP|RS|QA)\d{2}[：:]\s*"), ""),
    (re.compile(r"虛構的"), ""),
    (re.compile(r"虛構"), ""),
]

HIDE_LINE: list[re.Pattern[str]] = [
    re.compile(r"^(?:模擬資料|示範資料|虛構資料)\s*(?:[（(]\s*虛構\s*[)）])?\s*[。.]?$"),
    re.compile(r"^本文件為黑客松"),
]

_LEAD = re.compile(r"^[\s>*_#\-|]+")
_TAIL = re.compile(r"[*_]+$")


def display_text(s: str | None) -> str:
    if s is None:
        return ""
    out = str(s)
    for pat, to in INLINE:
        out = pat.sub(to, out)
    return out


def display_name(s: str | None) -> str:
    return display_text(s).strip()


def hidden_line(line: str) -> bool:
    core = _TAIL.sub("", _LEAD.sub("", line)).strip()
    return bool(core) and any(p.search(core) for p in HIDE_LINE)


def display_body(s: str | None) -> str:
    if s is None:
        return ""
    return "\n".join(display_text(line) for line in str(s).split("\n") if not hidden_line(line))
