"""模擬案件持久快照。取件介面唯讀；重送同一 confirmation token 回同一案件。"""
from copy import deepcopy
import json
from uuid import uuid4

from ... import state as partner_state
from . import session


def read() -> dict:
    path = partner_state.RUNTIME_DIR / "personal-cases.json"
    with session.LOCK:
        return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}


def write(items: dict) -> None:
    with session.LOCK:
        session.write_json(partner_state.RUNTIME_DIR / "personal-cases.json", items)


def by_token(token: str) -> dict | None:
    return next((c for c in read().values() if c["confirmation_token"] == token), None)


def create(token: str, package: dict) -> dict:
    with session.LOCK:
        items = read()
        existing = next((c for c in items.values() if c["confirmation_token"] == token), None)
        if existing:
            return existing
        case_id = "PL-" + uuid4().hex[:12].upper()
        case = deepcopy(package) | {"case_id": case_id, "status": "待銀行審查", "submitted_at": session.now(),
                                    "confirmation_token": token, "simulation": True}
        case["draft"]["case_no"] = case_id
        for form in case["attachment_forms"].values():
            form["case_no"] = case_id
        items[case_id] = case
        write(items)
        return case


def public(case: dict) -> dict:
    return {k: v for k, v in case.items() if k != "confirmation_token"}
