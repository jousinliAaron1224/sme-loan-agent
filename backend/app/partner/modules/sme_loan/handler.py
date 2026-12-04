"""企業貸款模組接到共用 API 與 Agent 迴圈的介面（modules/handlers.py 對照表用）。"""
from __future__ import annotations

from ... import state
from ...engine import store
from . import facts as fx
from . import flow, service, tools
from .const import CID

ID = "sme-loan"
SLOTS = service.SLOTS


def begin() -> None:
    service.begin()


def tick() -> None:
    service.tick()


def facts():
    return fx.build()


def steps(f) -> list[dict]:
    return flow.steps(f)


def panels(f) -> list[dict]:
    return flow.views(f)


def decorate(nodes: list[dict]) -> None:
    for n in nodes:
        if n["stage"] == "brief":
            n["questions"] = service.questions()


def event(name: str, value: dict, confirm: bool):
    return flow.event(name, value, confirm)


def situation() -> list[str]:
    return service.situation()


def book_callback(slot: str) -> None:
    service.book_callback(slot)


def company() -> str:
    return store.borrower(CID)["name"]


def first_question() -> str:
    return service.QUESTION["purpose"]
