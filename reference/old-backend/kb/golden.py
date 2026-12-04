"""黃金測試集（F-15）：讀 data/kb_golden.jsonl、算 recall@5 與找不到的正確率。測試與 scripts/eval_kb.py 共用。"""
from __future__ import annotations

import json
from pathlib import Path

from .search import KnowledgeBase


def load_golden(path: Path) -> list[dict]:
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]


def evaluate(kb: KnowledgeBase, rows: list[dict]) -> dict:
    details = []
    for row in rows:
        result = kb.search(row["question"])
        docs = [p.doc_id for p in result.passages]
        expected = row.get("doc_id")
        ok = (expected in docs) if expected else result.status == "not_found"
        details.append({**row, "ok": ok, "status": result.status, "coverage": result.coverage, "ids": result.ids})
    answerable = [d for d in details if d.get("doc_id")]
    unanswerable = [d for d in details if not d.get("doc_id")]
    return {
        "recall_at_5": sum(d["ok"] for d in answerable) / len(answerable) if answerable else 0.0,
        "not_found_ok": sum(d["ok"] for d in unanswerable),
        "not_found_total": len(unanswerable),
        "details": details,
    }
