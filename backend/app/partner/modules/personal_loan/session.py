"""個人信貸的 Demo 對話，和企業工作台分開保存。"""
import json
from pathlib import Path
from threading import RLock
from time import time

from ... import state as partner_state
from ...config import DEMO_DATE
from ...state import ActionError, NeedConfirm, now
from .engine import policy

LOCK = RLock()
PURPOSE_OPTIONS = ["居家翻修", "進修", "醫療", "生活週轉"]
_conversation: dict | None = None
_loaded_path: Path | None = None


def initial() -> dict:
    return {
        "epoch": time(), "started": False, "stage": "consult", "at": "basic",
        "seq": 2, "signed": {}, "audit": [], "parked": [],
        "chat": [
            {"id": 1, "who": "agent", "text": "您好，我是華南銀行 AI 金融夥伴，將協助您試算還款並準備個人信貸申請。",
             "at": now(), "facts": {}, "step": "", "options": []},
            {"id": 2, "who": "agent", "text": "請問本次借款的用途為何？",
             "at": now(), "facts": {}, "step": "", "options": PURPOSE_OPTIONS},
        ],
        "personal": {
            "values": {"deferred": 0, "months": policy()["default_months"]},
            "sources": {}, "selected": None, "draft": None, "docs": {}, "pending": None, "case_id": None,
        },
    }


def get() -> dict:
    global _conversation, _loaded_path
    path = partner_state.RUNTIME_DIR / "personal-state.json"
    with LOCK:
        if _conversation is None or _loaded_path != path:
            _conversation = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else initial()
            _loaded_path = path
        return _conversation


def save() -> None:
    with LOCK:
        write_json(partner_state.RUNTIME_DIR / "personal-state.json", get())


def write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def say(text: str, who: str = "agent", step: str = "", options: list[str] | None = None) -> None:
    s = get()
    s["seq"] += 1
    s["chat"].append({"id": s["seq"], "who": who, "text": text, "at": now(),
                      "step": step, "facts": {}, "options": options or []})


def audit(actor: str, action: str, basis: str = "") -> None:
    get()["audit"].append({"at": now(), "actor": actor, "action": action, "basis": basis})


def new_conversation(confirm: bool) -> None:
    s = get()
    if not confirm:
        line = "已送出的申請會保留。" if s["stage"] == "submitted" else "目前填寫的申請資料將清空。"
        raise NeedConfirm({"action": "new_chat", "title": "開啟新對話", "lines": [line], "params": {}})
    audit("客戶", "開啟新對話")
    parked = s["parked"]
    if s["stage"] == "submitted":
        parked = [*parked, snapshot(s)]
    new = initial()
    for message in new["chat"]:
        message["id"] += s["seq"]
    new.update(parked=parked, audit=s["audit"], seq=s["seq"] + new["seq"])
    s.clear()
    s.update(new)


def snapshot(s: dict) -> dict:
    return {k: v for k, v in s.items() if k not in ("audit", "parked")}


def resume(index: int) -> None:
    s = get()
    parked = list(s["parked"])
    if not 0 <= index < len(parked):
        raise ActionError("查無此申請")
    selected = parked.pop(index)
    if s["started"]:
        parked.append(snapshot(s))
    resumed = selected | {"parked": parked, "audit": s["audit"], "seq": s["seq"]}
    s.clear()
    s.update(resumed)


def reset() -> None:
    with LOCK:
        s = get()
        s.clear()
        s.update(initial())
        save()
