#!/usr/bin/env python3
"""跑檢索黃金測試集（F-15），印出每題結果與 recall@5。離線、不需要金鑰。

用法：python scripts/eval_kb.py   （用 backend/.venv 或任何 Python 3.10+ 都可以，不需要第三方套件）
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.kb.golden import evaluate, load_golden  # noqa: E402
from app.kb.search import KnowledgeBase  # noqa: E402

report = evaluate(KnowledgeBase.from_dirs(ROOT / "data" / "kb"), load_golden(ROOT / "data" / "kb_golden.jsonl"))
for d in report["details"]:
    expect = d.get("doc_id") or "not_found"
    print(f"{'OK ' if d['ok'] else 'BAD'} {d['id']} 期望 {expect:<9} 得到 {d['status']:<9} 覆蓋率 {d['coverage']:.3f} {d['ids'][:3]}  {d['question']}")
print(f"\nrecall@5 = {report['recall_at_5']:.1%}；找不到題正確 {report['not_found_ok']}/{report['not_found_total']}")
