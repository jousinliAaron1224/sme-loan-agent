"""企業開戶模組接到共用 API 與 Agent 迴圈的介面（modules/handlers.py 對照表用）。"""
from __future__ import annotations

from ... import state
from . import engine, flow, forms, service, tools

ID = service.ID
SLOTS = ["今天 14:00–16:00", "今天 16:00–17:30", "明天 10:00–12:00", "明天 14:00–16:00"]
FORMS = forms.FORMS


def begin() -> None:
    service.begin()


def tick() -> None:
    service.tick()


def facts():
    return flow.facts()


def steps(f) -> list[dict]:
    return flow.steps(f)


def panels(f) -> list[dict]:
    return flow.views(f)


def decorate(nodes: list[dict]) -> None:
    pass


def event(name: str, value: dict, confirm: bool):
    return flow.event(name, value, confirm)


def situation() -> list[str]:
    return service.situation()


def book_callback(slot: str) -> None:
    service.book_callback(slot, SLOTS)


def company() -> str:
    return service.m()["f"].get("name", "")


def first_question() -> str:
    return service.first_question()


def form(code: str) -> tuple[dict, object]:
    f = flow.facts()
    return FORMS[code](f), f


def document(code: str) -> dict:
    d = engine.documents()[code]
    item = next((i for i in service.checklist()["items"] if i["code"] == code), None) if state.get()["module"] == ID else None
    return {"code": code, "name": d["name"], "plain_name": d["name"], "desc": d["desc"], "where": d["where"], "when": d["when"], "item": item, "has_form": False, "source": []}
