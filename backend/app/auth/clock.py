"""可替換的時鐘：token 到期與登入鎖定都從這裡拿時間，測試用 set_clock() 換成假的（T-HN-060、061）。"""
from __future__ import annotations

import datetime as dt
import time
from typing import Callable

TW = dt.timezone(dt.timedelta(hours=8))  # 容器沒有時區資料，固定用台灣時間（UTC+8），跟 wealth/audit.py 一致

_now: Callable[[], float] = time.time


def now() -> float:
    """現在的 Unix 秒數（float）。"""
    return _now()


def now_ms() -> int:
    return int(now() * 1000)


def now_iso() -> str:
    """台灣時間 ISO 字串（到秒、帶 +08:00），登入紀錄、更新時間、稽核共用。"""
    return dt.datetime.fromtimestamp(now(), TW).isoformat(timespec="seconds")


def set_clock(fn: Callable[[], float]) -> None:
    global _now
    _now = fn


def reset_clock() -> None:
    set_clock(time.time)
