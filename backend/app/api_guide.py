"""官網 AI 小幫手 API（README 22.4／8.4）。

公開（/api/public/guide/*，不用登入，自動落在 PUBLIC_PREFIXES 白名單；回應不含行員資料，T-HN-136／T-HN-156）：
  GET  /catalog    功能目錄＋開場快速選項
  POST /chat       {conversation_id, message, page?} → NDJSON 串流（事件見 app/guide/types.py）；受 F-271 限制
  POST /reset      {conversation_id} → 清掉這段對話
  POST /handoffs   建立留言單，body 要帶 confirmed: true；受 F-271 限制（同 IP 計數）
後台（/api/guide/*，要行員登入；客服主管、管理員；F-274）：
  GET   /handoffs          留言清單
  PATCH /handoffs/{id}     {status: pending|contacted}，寫稽核
公開 API 的錯誤：{"detail": 中文訊息}（字串，官網前端直接顯示）；429 另帶 Retry-After 標頭。
"""
from __future__ import annotations

import json
from typing import Iterator, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from .auth.deps import request_actor, require_roles
from .config import load_settings
from .guide import agent, data, handoffs, limits, state

router = APIRouter(prefix="/api/public/guide")
staff_router = APIRouter(prefix="/api/guide")
GUIDE_INBOX_ROLES = ("service_supervisor", "admin")


def _err(status: int, message: str, retry_after: int | None = None) -> HTTPException:
    return HTTPException(status, detail=message, headers={"Retry-After": str(retry_after)} if retry_after else None)


def client_ip(request: Request) -> str:
    for h in ("cf-connecting-ip", "x-real-ip"):
        if request.headers.get(h):
            return request.headers[h].strip()
    fwd = request.headers.get("x-forwarded-for", "")
    if fwd:
        return fwd.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def _rate(request: Request) -> None:
    ip = client_ip(request)
    msg = limits.take_ip(ip)
    if msg:
        raise _err(429, msg, limits.retry_after(ip))


@router.get("/catalog")
def catalog() -> dict:
    return {"assistant_name": data.ASSISTANT_NAME, "greeting": data.GREETING,
            "features": data.features(), "openers": data.openers()}


class ChatIn(BaseModel):
    conversation_id: str
    message: str
    page: Literal["home", "other", "personal", "business"] = "other"


@router.post("/chat")
def chat(body: ChatIn, request: Request) -> StreamingResponse:
    settings = load_settings()
    if not state.valid_id(body.conversation_id):
        raise _err(400, "對話編號格式不對，請按「重新開始」。")
    msg = limits.check_length(body.message)
    if msg:
        raise _err(400, msg)
    conv = state.peek(body.conversation_id)
    if conv is not None and conv.turns >= settings.guide_max_turns:
        raise _err(429, limits.turns_message(settings.guide_max_turns))
    _rate(request)
    conv = state.get(body.conversation_id)

    def stream() -> Iterator[str]:
        if not conv.lock.acquire(blocking=False):
            yield json.dumps({"type": "error", "message": "上一則訊息還在處理中，請稍等。"}, ensure_ascii=False) + "\n"
            left = max(0, settings.guide_max_turns - conv.turns)
            yield json.dumps({"type": "done", "status": "error", "turn": conv.turns, "turns_used": conv.turns,
                              "remaining_turns": left, "turns_left": left}, ensure_ascii=False) + "\n"
            return
        try:
            for event in agent.run_turn(conv, body.message, body.page):
                yield json.dumps(event, ensure_ascii=False) + "\n"
        finally:
            conv.lock.release()
    return StreamingResponse(stream(), media_type="application/x-ndjson")


class ResetIn(BaseModel):
    conversation_id: str


@router.post("/reset")
def reset_conversation(body: ResetIn) -> dict:
    return {"ok": True, "cleared": state.drop(body.conversation_id)}


@router.post("/handoffs")
def create_handoff(body: dict, request: Request) -> dict:
    _rate(request)
    try:
        h = handoffs.create(body)
    except handoffs.HandoffError as exc:
        raise _err(400, str(exc))
    return {"id": h["handoff_id"], "handoff_id": h["handoff_id"], "status": h["status"],
            "message": f"已收到，留言編號 {h['handoff_id']}。行員會在你方便的時段聯絡你。"}


# ---------------------------------------------------------------- 後台（F-274，P1）
@staff_router.get("/handoffs")
def list_handoffs(user: dict = Depends(require_roles(*GUIDE_INBOX_ROLES))) -> dict:
    items = handoffs.list_all()
    return {"items": items, "pending_count": sum(1 for h in items if h["status"] == "pending")}


class StatusIn(BaseModel):
    status: Literal["pending", "contacted"]


@staff_router.patch("/handoffs/{handoff_id}")
def patch_handoff(handoff_id: str, body: StatusIn, request: Request,
                  user: dict = Depends(require_roles(*GUIDE_INBOX_ROLES))) -> dict:
    from .wealth import audit
    try:
        h = handoffs.set_status(handoff_id, body.status, user.get("user_id"))
    except KeyError:
        raise HTTPException(404, f"沒有這張留言單：{handoff_id}")
    name, uid = request_actor(request, "行員")
    audit.append(name, "guide_handoff_status", handoff_id, {"status": body.status}, actor_id=uid)
    return h


def reset() -> None:
    """/api/reset 用：清掉記憶體裡的對話與 IP 計數（留言單檔只增不改，不清）。"""
    state.clear()
    limits.reset()
