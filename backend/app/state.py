"""單一客戶的狀態（記憶體＋data/runtime/state.json）。reset 回 demo 初始狀態。"""
from __future__ import annotations

import json
import threading
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from typing import Any

from .config import DEMO_DATE, RUNTIME_DIR

TPE = timezone(timedelta(hours=8))
LOCK = threading.RLock()
VERSION = 3
_state: dict[str, Any] | None = None


class ActionError(ValueError):
    """使用者看得懂的錯誤。"""


class NeedConfirm(Exception):
    def __init__(self, payload: dict):
        self.payload = payload


def now() -> str:
    return f"{DEMO_DATE} {datetime.now(TPE):%H:%M}"


def clock(ts: float) -> str:
    return f"{datetime.fromtimestamp(ts, TPE):%H:%M}"


def initial() -> dict:
    return {"version": VERSION, "seq": 0, "epoch": datetime.now(TPE).timestamp(), "module": None, "stage": "consult", "product_code": None,
            "requested_amount": None, "tenor_months": None, "purpose_text": None, "facility_type": None, "purpose_code": None,
            "answers": {}, "answer_src": {}, "docs": {}, "consent": False, "chat": [], "panels": [], "qa": {}, "progress": [],
            "callback": None, "at": "", "signed": {}, "extra_docs": {}, "parked": [], "audit": []}


def get() -> dict:
    global _state
    with LOCK:
        if _state is None:
            try:
                _state = json.loads((RUNTIME_DIR / "state.json").read_text(encoding="utf-8"))
                if _state.get("version") != VERSION:
                    raise ValueError
            except (OSError, ValueError):
                reset()
        return _state


def reset() -> None:
    global _state
    with LOCK:
        _state = initial()
        from .modules.sme_loan import service
        service.greet()
        save()


def save() -> None:
    with LOCK:
        try:
            RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
            tmp = RUNTIME_DIR / "state.tmp"
            tmp.write_text(json.dumps(_state, ensure_ascii=False), encoding="utf-8")
            tmp.replace(RUNTIME_DIR / "state.json")
        except OSError:
            pass  # 唯讀檔案系統時只用記憶體


def next_id() -> int:
    s = get()
    s["seq"] += 1
    return s["seq"]


def say(text: str, who: str = "agent", facts: dict | None = None, step: str = "", options: list[str] | None = None) -> None:
    """facts：這句話裡的數字當時的出處（之後數字變了，舊訊息仍指向當時的來源）。step：這句話總結的工作頁步驟（可點「修改」）。"""
    get()["chat"].append({"id": next_id(), "who": who, "text": text, "at": now(), "facts": facts or {}, "step": step, "options": options or []})


def new_conversation() -> None:
    """開啟新對話：清空本次暫存；已送出的申請收到 parked，不受影響。"""
    global _state
    with LOCK:
        old = get()
        parked, log, seq = old["parked"], old["audit"], old["seq"]
        if old["stage"] == "submitted":
            parked = [*parked, {**old, "parked": [], "audit": []}]
        _state = initial() | {"parked": parked, "audit": log, "seq": seq}


def resume(i: int) -> None:
    """回到已送出的申請；填到一半的先收起來。"""
    global _state
    with LOCK:
        old = get()
        rest = list(old["parked"])
        if not 0 <= i < len(rest):
            raise ActionError("查無此申請")
        back = rest.pop(i)
        if old["module"]:
            rest.append({**old, "parked": [], "audit": []})
        _state = {**back, "parked": rest, "audit": old["audit"], "seq": old["seq"]}


@contextmanager
def submitted_case():
    """銀行端介面用：不論客戶正在看哪一件，都操作已送出的那件。"""
    global _state
    with LOCK:
        cur = get()
        i = next((k for k, p in enumerate(cur["parked"]) if p["stage"] == "submitted"), None)
        if cur["stage"] == "submitted" or i is None:
            yield
            return
        _state = {**cur["parked"][i], "audit": cur["audit"], "seq": cur["seq"]}
        try:
            yield
        finally:
            cur["seq"] = _state["seq"]
            cur["parked"][i] = {**_state, "audit": [], "parked": []}
            _state = cur


def audit(actor: str, action: str, basis: str = "") -> None:
    from .evidence import plain
    get()["audit"].append({"id": next_id(), "at": f"{DEMO_DATE} {datetime.now(TPE):%H:%M:%S}", "actor": actor, "action": plain(action), "basis": plain(basis)})
