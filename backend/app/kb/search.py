"""授信內規與產業概況：讀 Markdown、以二字詞計分找段落。"""
from __future__ import annotations

import math
import re
from functools import lru_cache

from ..config import DATA_DIR


@lru_cache(maxsize=1)
def docs() -> dict[str, dict]:
    out = {}
    for p in sorted((DATA_DIR / "kb").glob("*.md")):
        text = p.read_text(encoding="utf-8")
        _, fm, body = text.split("---", 2)
        meta = dict(line.split(":", 1) for line in fm.strip().splitlines() if ":" in line)
        meta = {k.strip(): v.strip() for k, v in meta.items()}
        body = "\n".join(ln for ln in body.splitlines() if not ln.startswith(">"))
        body = re.sub(r"[（(](?:虛構|模擬資料?|示範)[）)]", "", body).strip()
        body = re.sub(r"[（(][^（）()]*(?:KB-|R-C\d|X-0\d)[^（）()]*[）)]", "", body)
        body = re.sub(r"[、，]?\s*(?:KB-[A-Z]+-\d+|R-C\d+|X-0\d)(?:[、～–]?(?:KB-[A-Z]+-\d+|R-C\d+|X-0\d))*", "", body)
        body = re.sub(r"（[a-z_]+）", "", body).replace("示範內規", "內規").replace("合規規則 為 BLOCK", "不得送審").replace("為 BLOCK", "不得送審")
        title = re.sub(r"^示範銀行|重點摘要$|^示範", "", meta["title"])
        out[meta["doc_id"]] = {"doc_id": meta["doc_id"], "title": title, "category": meta["category"], "body": body}
    return out


def _grams(s: str) -> set[str]:
    s = re.sub(r"[^\w一-鿿]", "", s.lower())
    words = set(re.findall(r"[a-z]+|\d+", s))
    return words | {s[i:i + 2] for i in range(len(s) - 1)}


@lru_cache(maxsize=1)
def _passages() -> list[dict]:
    out = []
    for d in docs().values():
        for sec in re.split(r"(?m)^## ", d["body"])[1:]:
            head, _, body = sec.partition("\n")
            out.append({"doc_id": d["doc_id"], "title": d["title"], "heading": re.sub(r"^[一二三四五六七八九十]+、", "", head.strip()),
                        "text": body.strip(), "grams": _grams(d["title"] + head + body), "head_grams": _grams(d["title"] + head)})
    return out


def search(q: str, limit: int = 2) -> list[dict]:
    for a, b in (("差異", "差異 不一致"), ("對不起來", "不一致"), ("額度", "額度 週轉金"), ("抵押", "擔保品")):
        q = q.replace(a, b)
    ps, qg = _passages(), _grams(q)
    df = {g: sum(g in p["grams"] for p in ps) for g in qg}
    scored = []
    for p in ps:
        s = sum(math.log(1 + len(ps) / df[g]) * (2 if g in p["head_grams"] else 1) for g in qg if g in p["grams"])
        hit = sum(g in p["grams"] for g in qg) / max(1, len(qg))
        if hit >= 0.25:
            scored.append((s, p))
    scored.sort(key=lambda x: -x[0])
    return [{k: p[k] for k in ("doc_id", "title", "heading", "text")} for _, p in scored[:limit]]
