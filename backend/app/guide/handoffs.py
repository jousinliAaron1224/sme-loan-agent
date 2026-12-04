"""F-268 留言單（＋F-274 後端）：data/runtime/guide_handoffs.jsonl，只增不改（沿用 audit.py 的寫法）。

每行一個事件：{"event": "created", ...留言單欄位} 或 {"event": "status", "handoff_id", "status", "at", "actor_id"}。
刻意沒有修改或刪除行的函式；狀態變更另寫一行。稱呼與需求摘要存之前先遮罩（鐵律 33）。
"""
from __future__ import annotations

import datetime as dt
import json
import re
import threading
from pathlib import Path

from ..config import load_settings
from .masking import mask_text
from .types import HANDOFF_STATUS_LABELS, TIME_SLOTS

TW = dt.timezone(dt.timedelta(hours=8))
_lock = threading.Lock()
PHONE_RE = re.compile(r"^(?=(?:\D*\d){8,15}\D*$)[\d\-]+$")
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$")


class HandoffError(ValueError):
    """欄位格式錯（API 回 400）。"""


def path() -> Path:
    return load_settings().guide_handoffs_file


def _now() -> dt.datetime:
    return dt.datetime.now(TW).replace(tzinfo=None)


def _events() -> list[dict]:
    p = path()
    if not p.exists():
        return []
    out = []
    for line in p.read_text(encoding="utf-8").splitlines():
        try:
            out.append(json.loads(line))
        except ValueError:
            continue
    return out


def _append(entry: dict) -> None:
    p = path()
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def validate(body: dict) -> dict:
    """檢查並整理欄位；錯了丟 HandoffError（中文訊息）。"""
    if body.get("confirmed") is not True:
        raise HandoffError("請先在確認卡按「確認送出」。")
    name = str(body.get("name") or "").strip()
    if not 1 <= len(name) <= 20:
        raise HandoffError("稱呼請填 1～20 個字。")
    ctype = body.get("contact_method") or body.get("contact_type")   # 前端用 contact_method；contact_type 是別名
    contact = str(body.get("contact") or "").strip()
    if ctype == "phone":
        if not PHONE_RE.match(contact):
            raise HandoffError("電話請填 8～15 位數字（可以有 -）。")
    elif ctype == "email":
        if not EMAIL_RE.match(contact) or len(contact) > 100:
            raise HandoffError("Email 格式不對。")
    else:
        raise HandoffError("聯絡方式請選電話或 Email。")
    slots = body.get("time_slots")
    if slots is None and body.get("time_slot"):
        slots = [body["time_slot"]]
    slots = [s for s in dict.fromkeys(slots or []) if isinstance(s, str)]
    if not slots or any(s not in TIME_SLOTS for s in slots):
        raise HandoffError(f"方便的時段請從 {'、'.join(TIME_SLOTS)} 選。")
    summary = str(body.get("summary") or "").strip()
    if not 1 <= len(summary) <= 300:
        raise HandoffError("想處理的事請填 1～300 個字。")
    return {"name": mask_text(name), "contact_type": ctype, "contact": contact, "time_slots": slots,
            "summary": mask_text(summary), "conversation_id": str(body.get("conversation_id") or "")[:64]}


def create(body: dict) -> dict:
    clean = validate(body)
    now = _now()
    prefix = f"GL-{now:%Y%m%d}-"
    with _lock:
        n = sum(1 for e in _events() if e.get("event") == "created" and str(e.get("handoff_id", "")).startswith(prefix))
        entry = {"event": "created", "handoff_id": f"{prefix}{n + 1:03d}", "created_at": now.isoformat(timespec="seconds"),
                 **clean, "status": "pending"}
        _append(entry)
    return entry


def list_all() -> list[dict]:
    """後台留言清單（新的在前），狀態取最新一筆事件。"""
    items: dict[str, dict] = {}
    for e in _events():
        if e.get("event") == "created":
            items[e["handoff_id"]] = {k: v for k, v in e.items() if k != "event"}
        elif e.get("event") == "status" and e.get("handoff_id") in items:
            items[e["handoff_id"]]["status"] = e["status"]
    out = list(items.values())
    for it in out:
        it["status_label"] = HANDOFF_STATUS_LABELS.get(it.get("status", ""), it.get("status", ""))
    return sorted(out, key=lambda x: x.get("created_at", ""), reverse=True)


def pending_count() -> int:
    return sum(1 for h in list_all() if h.get("status") == "pending")


def set_status(handoff_id: str, status: str, actor_id: str | None = None) -> dict:
    if status not in HANDOFF_STATUS_LABELS:
        raise HandoffError(f"狀態只能是 {'、'.join(HANDOFF_STATUS_LABELS)}。")
    with _lock:
        if not any(h["handoff_id"] == handoff_id for h in list_all()):
            raise KeyError(handoff_id)
        _append({"event": "status", "handoff_id": handoff_id, "status": status,
                 "at": _now().isoformat(timespec="seconds"), "actor_id": actor_id})
    return next(h for h in list_all() if h["handoff_id"] == handoff_id)
