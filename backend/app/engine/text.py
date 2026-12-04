"""顯示前的文字處理：去掉（虛構）字樣、遮罩個資、金額與日期格式、禁用語檢查。"""
from __future__ import annotations

import re
from datetime import date
from typing import Any

_FAKE = re.compile(r"[（(](?:虛構|模擬)[）)]")
_ID = re.compile(r"FAKE-ID-([A-Z])(\d+)(\d{2})")
_TAX = re.compile(r"FAKE-TAX-[A-Z0-9]*?(\w{2})\b")


def clean_text(s: str) -> str:
    s = _FAKE.sub("", s)
    s = _ID.sub(lambda m: f"{m.group(1)}{'*' * len(m.group(2))}{m.group(3)}", s)
    return _TAX.sub(lambda m: f"******{m.group(1)}", s)


def clean(obj: Any) -> Any:
    if isinstance(obj, str):
        return clean_text(obj)
    if isinstance(obj, dict):
        return {k: clean(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [clean(v) for v in obj]
    return obj


def wan(n: float | int | None) -> str:
    if n is None:
        return "—"
    v = n / 10000
    return f"{v:,.0f} 萬元" if abs(v) >= 10 or v == int(v) else f"{v:,.1f} 萬元"


def wan1(n: float | int) -> str:
    """月付金、手續費、總成本：萬元，小數一位（指引 7.1 第 5 點）。"""
    return f"{n / 10000:,.1f} 萬元"


def pct(x: float | None, digits: int = 1) -> str:
    return "—" if x is None else f"{x * 100:.{digits}f}%"


def roc(d: str) -> str:
    x = date.fromisoformat(d)
    return f"民國 {x.year - 1911} 年 {x.month} 月 {x.day} 日"


def banned_hits(s: str, phrases: list[str]) -> list[str]:
    return [p for p in phrases if p in s]
