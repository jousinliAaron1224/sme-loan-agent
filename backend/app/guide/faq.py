"""F-266 公開常見問題檢索：只查 data/public/faq.json，不經模型。

照後台知識庫「關鍵字＋字詞重疊」的寫法另寫一份（7.2：不 import 後台知識庫模組，避免讀到內規）。
分數：關鍵字整詞命中每個 3 分、標題整句出現在問題裡 4 分、問題與標題的二字詞重疊每個 1 分。
"""
from __future__ import annotations

import re

from . import data

TOP_K = 3
MIN_SCORE = 3


def _bigrams(text: str) -> set[str]:
    s = re.sub(r"[\s，。？?！!、：:（）()「」]", "", text or "").lower()
    return {s[i:i + 2] for i in range(len(s) - 1)}


def search(query: str, k: int = TOP_K) -> list[dict]:
    q = (query or "").lower()
    qb = _bigrams(q)
    scored = []
    for item in data.faq_items():
        score = sum(3 for kw in item.get("keywords") or [] if kw.lower() in q)
        title = item["title"].lower()
        if title in q:
            score += 4
        score += len(qb & _bigrams(title))
        if score >= MIN_SCORE:
            scored.append((score, item))
    scored.sort(key=lambda x: -x[0])
    return [{"id": it["id"], "title": it["title"], "answer": it["answer"], "segment": it.get("segment", "all"),
             "score": s} for s, it in scored[:k]]
