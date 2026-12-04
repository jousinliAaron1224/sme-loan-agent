"""F-271 公開 API 用量上限：每段對話最多 N 輪、每個 IP 每小時最多 M 則、每則最多 K 字（數字在 config.py）。

時鐘可以替換（T-HN-151）：set_clock(lambda: 秒數)；reset_clock() 換回真的時鐘。
"""
from __future__ import annotations

import threading
import time
from collections import defaultdict, deque
from typing import Callable

from ..config import load_settings

WINDOW_SECONDS = 3600
_clock: Callable[[], float] = time.time
_lock = threading.Lock()
_ip_hits: dict[str, deque] = defaultdict(deque)


def now() -> float:
    return _clock()


def set_clock(fn: Callable[[], float]) -> None:
    global _clock
    _clock = fn


def reset_clock() -> None:
    global _clock
    _clock = time.time


def reset() -> None:
    with _lock:
        _ip_hits.clear()


def check_length(text: str) -> str | None:
    """回傳錯誤訊息（400）或 None。"""
    limit = load_settings().guide_max_chars
    if not (text or "").strip():
        return "請輸入想詢問的內容。"
    if len(text) > limit:
        return f"訊息太長了，每則最多 {limit} 字，請分幾次說。"
    return None


def take_ip(ip: str) -> str | None:
    """記一次這個 IP 的使用；超過上限回錯誤訊息（429）且不記。"""
    limit = load_settings().guide_ip_per_hour
    t = now()
    with _lock:
        q = _ip_hits[ip or "unknown"]
        while q and q[0] <= t - WINDOW_SECONDS:
            q.popleft()
        if len(q) >= limit:
            return f"這個網路位址一小時內的訊息太多了（上限 {limit} 則），請稍後再試，或直接撥打客服專線。"
        q.append(t)
    return None


def turns_message(limit: int) -> str:
    return f"這段對話已經 {limit} 輪了，請按「重新開始」開一段新的對話，或留言給行員。"


def retry_after(ip: str) -> int:
    with _lock:
        q = _ip_hits.get(ip or "unknown")
        if not q:
            return 0
        return max(1, int(q[0] + WINDOW_SECONDS - now()))
