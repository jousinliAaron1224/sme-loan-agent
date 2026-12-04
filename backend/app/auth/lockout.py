"""登入鎖定：同一個 Email 錯 5 次鎖 30 秒（對照法巴版 api/acct.js 的 login）。

狀態只放記憶體（重啟就解鎖，工程預設）；時間從 clock 拿，測試可以換時鐘。
"""
from __future__ import annotations

import math
import threading

from . import clock

MAX_TRY = 5
LOCK_SEC = 30

_lock = threading.Lock()
_state: dict[str, dict] = {}   # email → {"n": 錯幾次, "until": 鎖到幾點（秒）}


def seconds_left(email: str) -> int:
    """還要鎖幾秒（0 = 沒鎖）。"""
    with _lock:
        lk = _state.get(email) or {"n": 0, "until": 0.0}
        return max(0, math.ceil(lk["until"] - clock.now()))


def record_failure(email: str) -> tuple[bool, int]:
    """記一次失敗。回 (這次是否開始鎖定, 還可以再試幾次)。"""
    with _lock:
        lk = _state.setdefault(email, {"n": 0, "until": 0.0})
        lk["n"] = lk.get("n", 0) + 1
        if lk["n"] >= MAX_TRY:
            lk["n"] = 0
            lk["until"] = clock.now() + LOCK_SEC
        locked = lk["until"] > clock.now()
        return locked, MAX_TRY - lk["n"]


def record_success(email: str) -> None:
    with _lock:
        _state[email] = {"n": 0, "until": 0.0}


def reset_all() -> None:
    """測試用：清掉所有鎖定狀態（等同重啟）。"""
    with _lock:
        _state.clear()
