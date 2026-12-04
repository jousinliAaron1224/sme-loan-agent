"""F-16：向量召回（第三路）。

向量一律經 LLM 閘道算（鐵律 1），這裡只負責快取與相似度。閘道不支援 embedding（mock、anthropic、
bedrock 沒設 BEDROCK_EMBED_MODEL_ID）時，`build_vector_index()` 回 None，檢索自動只用兩路。

快取：`data/kb_cache/<模型 ID>.json`（不進 git），內容是 {段落 id: {"hash": 段落文字的 sha1, "vector": [...]}}；
文件改了（hash 不同）才重算那一段。
"""
from __future__ import annotations

import hashlib
import json
import math
import re
from pathlib import Path
from typing import Callable

from .chunker import Passage

Embed = Callable[[list[str], str], list[list[float]]]


def _unit(v: list[float]) -> list[float]:
    n = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / n for x in v]


def _hash(text: str) -> str:
    return hashlib.sha1(text.encode("utf-8")).hexdigest()


class VectorIndex:
    def __init__(self, vectors: dict[str, list[float]], embed: Embed, model: str):
        self.vectors = {pid: _unit(v) for pid, v in vectors.items()}
        self.embed = embed
        self.model = model

    def search(self, query: str, allowed: set[str], limit: int) -> list[tuple[str, float]]:
        q = _unit(self.embed([query], "query")[0])
        scored = [(pid, sum(a * b for a, b in zip(q, v))) for pid, v in self.vectors.items() if pid in allowed]
        scored.sort(key=lambda x: (-x[1], x[0]))
        return scored[:limit]


def build_vector_index(passages: list[Passage], embed: Embed, model: str, cache_dir: Path | None) -> VectorIndex:
    cache_file = cache_dir / f"{re.sub(r'[^A-Za-z0-9._-]', '_', model)}.json" if cache_dir else None
    cache: dict = {}
    if cache_file and cache_file.is_file():
        try:
            cache = json.loads(cache_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            cache = {}
    vectors: dict[str, list[float]] = {}
    missing = []
    for p in passages:
        hit = cache.get(p.id)
        if hit and hit.get("hash") == _hash(p.text_index):
            vectors[p.id] = hit["vector"]
        else:
            missing.append(p)
    if missing:
        for p, v in zip(missing, embed([p.text_index for p in missing], "document")):
            vectors[p.id] = v
        if cache_file:
            cache_file.parent.mkdir(parents=True, exist_ok=True)
            payload = {p.id: {"hash": _hash(p.text_index), "vector": vectors[p.id]} for p in passages}
            cache_file.write_text(json.dumps(payload), encoding="utf-8")
    return VectorIndex(vectors, embed, model)
