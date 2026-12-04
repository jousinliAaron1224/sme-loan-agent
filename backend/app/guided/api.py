"""F-284 引導式工作頁 API（README 23.4.2）。六個模組共用一個 router，依路徑的 {module} 找 backend/app/<module>/guided.py 的 FLOW。

GET  /api/{module}/guided/{subject_id}          目前狀態（JSON）
POST /api/{module}/guided/{subject_id}/event    {event, value} → NDJSON：progress*、error?、state、done
POST /api/{module}/guided/{subject_id}/chat     {text} → NDJSON：state、done（不推進步驟）

全部要行員登入，權限 = 這個角色可用的模組（auth.roles.modules_for）；模組還沒有 guided.py → 404。
模組子代理不用改 main.py：放好 <module>/guided.py 的 FLOW 就會被找到。
"""
from __future__ import annotations

import importlib
import json
from typing import Any, Iterator

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from ..auth.deps import current_user
from ..auth.roles import modules_for
from . import engine
from .engine import BaseFlow
from .types import EVENTS, MODULES

router = APIRouter(prefix="/api")


def get_flow(module: str) -> BaseFlow:
    if module not in MODULES:
        raise HTTPException(404, "沒有這個模組")
    try:
        mod = importlib.import_module(f"app.{module}.guided")
    except ModuleNotFoundError as e:
        if e.name == f"app.{module}.guided":
            raise HTTPException(404, "此模組尚未提供引導式工作頁") from None
        raise
    flow = getattr(mod, "FLOW", None)
    if flow is None:
        raise HTTPException(404, "此模組尚未提供引導式工作頁")
    return flow


def _auth(request: Request, module: str) -> dict:
    if module not in MODULES:
        raise HTTPException(404, "沒有這個模組")
    user = current_user(request)
    if module not in modules_for(user.get("role", "")):
        raise HTTPException(403, "沒有這個模組的權限")
    return user


def _flow_session(request: Request, module: str, subject_id: str):
    user = _auth(request, module)
    flow = get_flow(module)
    try:
        engine.open_session(flow, subject_id, user)
    except KeyError:
        raise HTTPException(404, f"找不到：{subject_id}") from None
    return flow, user


def _ndjson(events: Iterator[dict]) -> StreamingResponse:
    def body():
        for e in events:
            yield json.dumps(e, ensure_ascii=False) + "\n"
    return StreamingResponse(body(), media_type="application/x-ndjson")


class EventBody(BaseModel):
    event: str
    value: dict[str, Any] | None = None


class ChatBody(BaseModel):
    text: str


@router.get("/{module}/guided/{subject_id}")
def get_state(module: str, subject_id: str, request: Request):
    flow, user = _flow_session(request, module, subject_id)
    return engine.open_session(flow, subject_id, user).to_state()


@router.post("/{module}/guided/{subject_id}/event")
def post_event(module: str, subject_id: str, body: EventBody, request: Request):
    if body.event not in EVENTS:
        raise HTTPException(400, "不支援的操作")
    flow, user = _flow_session(request, module, subject_id)
    return _ndjson(engine.handle(flow, subject_id, user, body.event, body.value))


@router.post("/{module}/guided/{subject_id}/chat")
def post_chat(module: str, subject_id: str, body: ChatBody, request: Request):
    flow, user = _flow_session(request, module, subject_id)
    return _ndjson(engine.chat(flow, subject_id, user, body.text.strip()))
