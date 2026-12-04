"""收件案件的記憶體儲存＋只增不改的稽核。"""
from __future__ import annotations

import threading
import time
from datetime import datetime, timedelta, timezone

TPE = timezone(timedelta(hours=8))
LOCK = threading.RLock()
CASES: dict[str, dict] = {}
AUDIT: list[dict] = []          # 只增不改：只有 _audit() 會 append
_seq = 0
_mode: str | None = None        # 執行中切換（PUT /api/intake/mode）；None＝看環境變數 BANK_MODE

MODULE_NAMES = {"sme-loan": "企業貸款", "biz-account": "企業開戶", "trade-lc": "進口開狀", "payroll": "薪資轉帳"}
TODO, DONE = "todo", "done"


def now() -> str:
    return datetime.now(TPE).strftime("%Y-%m-%d %H:%M:%S")


def _audit(case_id: str, actor: str, action: str, detail: str = "") -> None:
    AUDIT.append({"at": now(), "ts": time.time(), "case_id": case_id, "actor": actor, "action": action, "detail": detail})


def reset() -> None:
    global _seq, _mode
    with LOCK:
        CASES.clear()
        _seq = 0
        _mode = None
        _audit("", "系統", "重置收件")


def mode_override() -> str | None:
    return _mode


def set_mode(mode: str | None, actor: str) -> None:
    global _mode
    _mode = mode
    _audit("", actor, "切換銀行端模式", mode or "依環境變數")


def _current(c: dict) -> str | None:
    return next((n["id"] for n in c["nodes"] if n["status"] != DONE), None)


def submit(module: str, payload: dict, internal: dict, nodes: list[dict], customer: str = "", actor: str = "客戶") -> str:
    """nodes：[{id, label}]（銀行端要做的節點，依序）。回 case_id。"""
    global _seq
    with LOCK:
        _seq += 1
        case_id = f"IN-{datetime.now(TPE):%m%d}-{_seq:03d}"
        c = {"module": module, "module_name": MODULE_NAMES.get(module, module), "case_id": case_id, "submitted_at": now(), "customer": customer,
             "payload": payload, "internal": internal,
             "nodes": [{"id": n["id"], "label": n["label"], "status": TODO, "done_at": "", "by": ""} for n in nodes],
             "current": None, "referral": None}
        c["current"] = _current(c)
        CASES[case_id] = c
        _audit(case_id, actor, "送件", MODULE_NAMES.get(module, module))
        return case_id


def get(case_id: str) -> dict | None:
    return CASES.get(case_id)


def all_cases() -> list[dict]:
    return sorted(CASES.values(), key=lambda c: c["submitted_at"] + c["case_id"], reverse=True)


def mark(case_id: str, node_id: str, actor: str) -> bool:
    """把某節點標成完成（企業端自動通過時同步用）。"""
    with LOCK:
        c = CASES.get(case_id)
        n = next((x for x in c["nodes"] if x["id"] == node_id), None) if c else None
        if n is None or n["status"] == DONE:
            return False
        n.update(status=DONE, done_at=now(), by=actor)
        c["current"] = _current(c)
        _audit(case_id, actor, f"完成：{n['label']}")
        return True


def advance(case_id: str, actor: str) -> dict:
    """推進到下一個節點：把目前節點標成完成。回推進的節點；已全部完成丟 ValueError。"""
    with LOCK:
        c = CASES[case_id]
        cur = _current(c)
        if cur is None:
            raise ValueError("案件已全部完成")
        mark(case_id, cur, actor)
        return next(n for n in c["nodes"] if n["id"] == cur)


def passed(node: dict) -> bool | None:
    """企業端銀行節點（帶 intake_case）在後台完成了沒；查無案件回 None（例如伺服器重啟過）。"""
    c = CASES.get(node.get("intake_case") or "")
    if c is None:
        return None
    n = next((x for x in c["nodes"] if x["id"] == node.get("stage")), None)
    return None if n is None else n["status"] == DONE


def sync(node: dict) -> None:
    """企業端自動通過（auto 模式）時，後台案件同步標完成。"""
    if node.get("intake_case") in CASES:
        mark(node["intake_case"], node["stage"], "銀行端自動通過")


def audit_of(case_id: str) -> list[dict]:
    return [dict(a) for a in AUDIT if a["case_id"] == case_id]


def write_audit(case_id: str, actor: str, action: str, detail: str = "") -> None:
    _audit(case_id, actor, action, detail)
