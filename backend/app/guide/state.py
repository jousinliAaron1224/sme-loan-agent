"""對話狀態（7.4）：放記憶體，key 是前端產生的 conversation_id；閒置 30 分鐘（工程預設）清掉；不寫檔。"""
from __future__ import annotations

import re
import threading
from dataclasses import dataclass, field
from typing import Any

from ..config import load_settings
from . import limits

ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


@dataclass
class Conversation:
    conversation_id: str
    messages: list[dict[str, Any]] = field(default_factory=list)
    turns: int = 0
    questions: int = 0                 # 這次需求已經問了幾題（給出推薦、回答或留言後歸零；F-263）
    pending_results: list[dict] = field(default_factory=list)  # ask_choice 的 tool_result，等客戶回答時一起送
    asked: list[str] = field(default_factory=list)  # 問過的題目文字（同一題同一段對話最多問一次；README 變更第三份 4.6）
    last_active: float = 0.0
    lock: threading.Lock = field(default_factory=threading.Lock)


_lock = threading.Lock()
_convs: dict[str, Conversation] = {}


def valid_id(conversation_id: str) -> bool:
    return bool(ID_RE.match(conversation_id or ""))


def _purge(t: float) -> None:
    idle = load_settings().guide_idle_minutes * 60
    for cid in [c for c, v in _convs.items() if v.last_active and t - v.last_active > idle]:
        _convs.pop(cid, None)


def get(conversation_id: str) -> Conversation:
    t = limits.now()
    with _lock:
        _purge(t)
        conv = _convs.get(conversation_id)
        if conv is None:
            conv = _convs[conversation_id] = Conversation(conversation_id)
        conv.last_active = t
        return conv


def peek(conversation_id: str) -> Conversation | None:
    with _lock:
        _purge(limits.now())
        return _convs.get(conversation_id)


def drop(conversation_id: str) -> bool:
    with _lock:
        return _convs.pop(conversation_id, None) is not None


def clear() -> None:
    with _lock:
        _convs.clear()
