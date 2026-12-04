"""模型輸出檢查：禁用語、以及「數字只能來自程式計算或對話」。不過就改用程式產生的文字。"""
from __future__ import annotations

import re
from typing import Any

from ..engine import store
from ..engine.text import banned_hits

_NUM = re.compile(r"\d[\d,]*(?:\.\d+)?")


def _floats(text: str) -> list[float]:
    return [float(m.group().replace(",", "")) for m in _NUM.finditer(text)]


def _facts(obj: Any, out: set[float]) -> None:
    if isinstance(obj, bool) or obj is None:
        return
    if isinstance(obj, (int, float)):
        out.add(abs(float(obj)))
    elif isinstance(obj, str):
        out.update(_floats(obj))
    elif isinstance(obj, dict):
        for v in obj.values():
            _facts(v, out)
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            _facts(v, out)


def unknown_numbers(text: str, facts: Any) -> list[float]:
    known: set[float] = set()
    _facts(facts, known)
    variants = set(known)
    for k in known:  # 元→萬、小數→百分比
        variants |= {k / 10000, k * 100, k * 10000}
    # 句首的條列編號（1. 2.）不算；其他數字一律要有來源
    body = re.sub(r"(?m)^\s*\d{1,2}[.、)]\s*", "", text)
    return [n for n in _floats(body) if not any(abs(n - v) <= max(0.05, abs(v) * 0.0006) for v in variants)]


_TONE = re.compile(r"你|老闆|喔|啦|吧|[！!]|建議先|可能會|紅燈|\d\s*(?:萬(?!元)|元)")


def tone(text: str) -> list[str]:
    """文字撰寫規範（指引 7.1）：口語詞、金額單位。"""
    return [f"用語：{m}" for m in _TONE.findall(text)]


def check(text: str, facts: Any) -> list[str]:
    bad = [f"禁用語：{p}" for p in banned_hits(text, store.policy()["banned_phrases"])]
    return bad + tone(text) + [f"沒有來源的數字：{n:g}" for n in unknown_numbers(text, facts)]
