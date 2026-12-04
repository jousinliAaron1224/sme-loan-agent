"""示範結果（fixture）查找：mock adapter 與 aws 失敗時的備援都從 `data/demo/fixtures/` 讀。

每個 fixture 是一個 JSON 檔：
  {"note": "...", "kind": "transcript|guardrails|sentiment",
   "match": {"filenames": ["meeting_wang"], "sha256": []},   # 檔名比對用主檔名（不含副檔名）
   "default": true,                                          # mock 模式找不到對應檔案時用這份
   "result": {...}}
查找順序：sha256 完全相同 → 主檔名相同 → （只有允許時）這一類的 default。
aws 失敗時只用「這個檔案自己的」fixture（不用 default），避免把別人的結果當成這個檔案的結果。
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def _load_all(fixtures_dir: Path) -> list[dict[str, Any]]:
    items = []
    if not fixtures_dir.is_dir():
        return items
    for path in sorted(fixtures_dir.glob("*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue  # 壞掉的 fixture 不讓服務掛掉；測試會檢查格式
        if isinstance(data, dict) and data.get("kind"):
            data["_file"] = path.name
            items.append(data)
    return items


def find_fixture(fixtures_dir: Path, kind: str, sha256: str = "", filename: str = "",
                 allow_default: bool = False) -> dict[str, Any] | None:
    """回傳 fixture 整份內容（含 result）；找不到回 None。"""
    candidates = [f for f in _load_all(fixtures_dir) if f.get("kind") == kind]
    stem = Path(filename).stem.lower() if filename else ""
    if sha256:
        for f in candidates:
            if sha256.lower() in [s.lower() for s in (f.get("match") or {}).get("sha256", [])]:
                return f
    if stem:
        for f in candidates:
            if stem in [Path(n).stem.lower() for n in (f.get("match") or {}).get("filenames", [])]:
                return f
    if allow_default:
        for f in candidates:
            if f.get("default"):
                return f
    return None
