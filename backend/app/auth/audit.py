"""帳號稽核紀錄（F-88、README 14.3.4）：只增不改。

改角色、改權限、改姓名（管理員改的）、重設密碼各寫一筆：記憶體清單＋`data/runtime/auth_audit.jsonl`（不進 git，
路徑可用環境變數 `AUTH_AUDIT_LOG` 改）。沿用 `backend/app/wealth/audit.py` 的寫法：刻意**沒有**修改或刪除的函式
（T-HN-064 檢查）；寫檔失敗只印警告，不擋流程。紀錄裡不放密碼或雜湊（鐵律 18）。
"""
from __future__ import annotations

import json
import os
import threading
from pathlib import Path

from ..config import REPO_ROOT
from . import clock

_lock = threading.Lock()
_entries: list[tuple[str, dict]] = []   # (稽核檔路徑, 紀錄)：寫檔失敗時的備援


def audit_path() -> Path:
    value = os.getenv("AUTH_AUDIT_LOG", "")
    return Path(value) if value.strip() else REPO_ROOT / "data" / "runtime" / "auth_audit.jsonl"


def append(actor: str, action: str, target: str, before=None, after=None, actor_name: str = "") -> dict:
    entry = {"ts": clock.now_iso(), "actor": actor, "actor_name": actor_name, "action": action,
             "target": target, "before": before, "after": after}
    path = audit_path()
    with _lock:
        _entries.append((str(path), entry))
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(entry, ensure_ascii=False) + "\n")
        except OSError as exc:  # 唯讀檔案系統等：記憶體仍有紀錄
            print(f"[auth_audit] 寫檔失敗：{type(exc).__name__}", flush=True)
    return dict(entry)


def entries(limit: int = 500) -> list[dict]:
    """新的在前。以檔案為準（重啟後還看得到）；讀不到檔案時用記憶體裡的。"""
    path = audit_path()
    with _lock:
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
            rows = [json.loads(x) for x in lines if x.strip()]
        except (OSError, ValueError):
            rows = [dict(e) for p, e in _entries if p == str(path)]
    return list(reversed(rows))[:limit]
