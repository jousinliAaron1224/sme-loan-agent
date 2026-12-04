"""稽核紀錄（F-28）：只增不改。

每個覆核相關動作（送出、核准、退回、理專改段落）寫一筆：記憶體清單＋`data/runtime/audit.jsonl`（不進 git，
路徑可用環境變數 `AUDIT_LOG` 改）。刻意**沒有**修改或刪除的函式（T-HN-029 檢查）；寫檔失敗只印警告，不擋流程。
"""
from __future__ import annotations

import datetime as dt
import json
import os
import threading
from pathlib import Path

from ..config import REPO_ROOT

TW = dt.timezone(dt.timedelta(hours=8))  # 容器沒有時區資料，固定用台灣時間（UTC+8）
_lock = threading.Lock()
_entries: list[dict] = []


def audit_path() -> Path:
    value = os.getenv("AUDIT_LOG", "")
    return Path(value) if value.strip() else REPO_ROOT / "data" / "runtime" / "audit.jsonl"


def now_text() -> str:
    """台灣時間 ISO 字串（到秒、不帶時區），稽核紀錄、送出與覆核時間共用。"""
    return dt.datetime.now(TW).replace(tzinfo=None).isoformat(timespec="seconds")


def append(actor: str, action: str, proposal_id: str, detail: dict | None = None, actor_id: str | None = None) -> dict:
    """actor＝顯示用姓名；actor_id＝登入帳號（F-94，舊紀錄沒有這個欄位）。"""
    entry = {"at": now_text(), "actor": actor, "action": action,
             "proposal_id": proposal_id, "detail": detail or {}}
    if actor_id:
        entry["actor_id"] = actor_id
    with _lock:
        _entries.append(entry)
        try:
            path = audit_path()
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(entry, ensure_ascii=False) + "\n")
        except OSError as exc:  # 唯讀檔案系統等：記憶體仍有紀錄
            print(f"[audit] 寫檔失敗：{exc}")
    return dict(entry)


def entries(proposal_id: str | None = None) -> list[dict]:
    with _lock:
        return [dict(e) for e in _entries if proposal_id is None or e["proposal_id"] == proposal_id]
