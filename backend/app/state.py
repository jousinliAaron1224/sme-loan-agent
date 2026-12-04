"""案件狀態、訊息、稽核日誌。存在記憶體並寫到 data/runtime/state.json（不進 git），reset 回 demo 初始狀態。"""
from __future__ import annotations

import json
import threading
from datetime import datetime, timedelta, timezone
from typing import Any

from .config import DEMO_DATE, RUNTIME_DIR
from .engine import documents, store

TPE = timezone(timedelta(hours=8))
LOCK = threading.RLock()
_state: dict[str, Any] | None = None

STAGES = {"consult": "諮詢", "prepare": "備件", "supplement": "待企業補件", "rm_review": "待 RM 覆核", "in_review": "送審中",
          "guarantee": "送信保", "signing": "核貸對保", "disbursed": "撥款"}
# 企業主按送出前可以改內容的階段
EDITABLE = ("consult", "prepare", "supplement")
QUESTIONS = ["purpose", "amount", "industry", "years", "collateral"]


class ActionError(ValueError):
    """使用者看得懂的錯誤。"""


def now() -> str:
    return f"{DEMO_DATE} {datetime.now(TPE):%H:%M}"


def _seed_docs(case_id: str) -> dict:
    periods = documents.latest_vat_periods(DEMO_DATE, 2)
    plain = store.documents_plain()
    c = store.case(case_id)
    return {code: {"file": f"{plain[code]['name']}.pdf", "date": c["applied_on"],
                   **({"periods": periods} if code == "D05" else {})} for code in c["documents_received"]}


def initial() -> dict:
    ini = store.load("demo/initial_state.json")
    cases = {}
    for cid, s in ini["cases"].items():
        base = store.case(cid)
        cases[cid] = {"stage": s["stage"], "product_code": s["product_code"], "requested_amount": None, "tenor_months": None,
                      "purpose_text": None, "facility_type": None, "purpose_code": None, "answers": {},
                      "docs": {} if "documents" in s else _seed_docs(cid), "consent": "documents" not in s, "todos": [],
                      "chat": [], "thread": [], "returns": [], "opinion": "", "handoff": False, "updated": base["applied_on"]}
    st = {"cases": cases, "audit": [], "rm_chat": {}, "protagonist": ini["protagonist"], "rm_name": ini["rm_name"],
          "branch": ini["branch"], "seq": 0}
    return st


def get() -> dict:
    global _state
    with LOCK:
        if _state is None:
            path = RUNTIME_DIR / "state.json"
            try:
                _state = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                reset()
        return _state


def reset() -> dict:
    global _state
    with LOCK:
        _state = initial()
        from . import service
        ini = store.load("demo/initial_state.json")
        for cid, s in ini["cases"].items():
            if cid == _state["protagonist"]:
                service.greet(cid)
            else:
                say(cid, f"{store.borrower(store.case(cid)['customer_id'])['name']}，你好。我是華南的 AI 申貸助理，最後是否核貸由行員決定。")
            if s.get("return_items"):
                service.add_todos(cid, s["return_items"], "", at=f"{store.case(cid)['applied_on']} 16:20")
        _state["audit"].clear()
        save()
        return _state


def save() -> None:
    with LOCK:
        try:
            RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
            tmp = RUNTIME_DIR / "state.tmp"
            tmp.write_text(json.dumps(_state, ensure_ascii=False), encoding="utf-8")
            tmp.replace(RUNTIME_DIR / "state.json")
        except OSError:
            pass  # 唯讀檔案系統時只用記憶體


def case(case_id: str) -> dict:
    c = get()["cases"].get(case_id)
    if c is None:
        raise ActionError("找不到這個案件")
    return c


def next_id() -> int:
    st = get()
    st["seq"] += 1
    return st["seq"]


def say(case_id: str, text: str, who: str = "agent", **extra) -> dict:
    """企業主聊天室的一則訊息。who：agent／owner／rm。"""
    m = {"id": next_id(), "who": who, "text": text, "at": now(), **extra}
    case(case_id)["chat"].append(m)
    return m


def audit(case_id: str, actor: str, action: str, basis: str = "") -> None:
    get()["audit"].append({"id": next_id(), "at": f"{DEMO_DATE} {datetime.now(TPE):%H:%M:%S}", "case_id": case_id,
                           "actor": actor, "action": action, "basis": basis})
