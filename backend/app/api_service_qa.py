"""流程 F 客服品質的 API（F-190～F-196，README 18.5）。全部限客服主管、管理員（SERVICE_QA_ROLES，後端檢查）。

- GET  /api/service-qa/calls                    → {calls: [CallQA.summary()], summary, session_id, scorecard}
- GET  /api/service-qa/calls/{call_id}          → CallQA.public()（逐字稿已遮罩）
- POST /api/service-qa/batch/run                → NDJSON：batch_start、qa_progress、finding_added、Agent 事件、call_scored、batch_done、done
- PATCH /api/service-qa/calls/{call_id}/coaching → CallQA.public()
- POST /api/service-qa/calls/{call_id}/coaching/send → NDJSON：停在 send_coaching 的 confirmation_required，之後走 /api/actions/{id}
- POST /api/service-qa/calls/{call_id}/escalate  → {case_id, escalation, call}

主代理接線：main.py include_router、/api/reset 呼叫 reset()、/api/actions 呼叫 check_action_role()；
home.py 的 POSTERS 加 POSTERS（callbacks、qa_summary），_todos 加 home_todos(user)。
"""
from __future__ import annotations

import json
import uuid
from typing import Any, Iterator

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from .auth.deps import api_error, request_actor, require_roles
from .auth.roles import SERVICE_QA_ROLES
from .service_qa import engine
from .service_qa.rules import QAError
from .service_qa.store import get_store, reset_store
from .service_qa.types import STEPS

router = APIRouter(prefix="/api/service-qa", dependencies=[Depends(require_roles(*SERVICE_QA_ROLES))])
WORKFLOW_ID = "service_qa"
STEP_LABEL = dict(STEPS)
TOOL_STEP = {"get_call": "transcript", "run_scorecard": "scorecard", "get_sentiment": "sentiment",
             "add_qa_finding": "findings", "draft_coaching": "coaching"}


def _sessions():
    from .main import sessions
    return sessions


def _bank():
    from .main import store
    return store


def _call(call_id: str):
    try:
        return get_store().call(call_id)
    except QAError as exc:
        raise HTTPException(404, str(exc)) from exc


def _session_for(owner: str, existing: str, user: dict | None):
    """拿這通（或 ALL）的 session；還在就沿用，不在（重置過）就新建。"""
    sessions = _sessions()
    s = sessions.get(existing) if existing else None
    if s is None:
        s = sessions.create(owner, WORKFLOW_ID)
    s.actor = user
    return s


def reset() -> None:
    """main.py 的 POST /api/reset 呼叫：通話狀態回到 data/service_qa/ 的初始。"""
    reset_store()


def check_action_role(session, action_id: str, approve: bool = True, user: dict | None = None) -> None:
    """main.py 的 POST /api/actions/{id} 在 loop.resume 前呼叫：send_coaching 要客服主管（或管理員）才能確認 → 否則 403。"""
    if not approve or session is None:
        return
    action = session.pending_action(action_id)
    if action is None or action.tool != "send_coaching":
        return
    role = (user or getattr(session, "actor", None) or {}).get("role", "")
    if role not in engine.SEND_ROLES:
        raise api_error(403, "forbidden", "送輔導需要「客服主管」角色。")


# ---------------------------------------------------------------- 讀
@router.get("/calls")
def calls(request: Request) -> dict:
    st = get_store()
    s = _session_for("ALL", st.chat_session_id, getattr(request.state, "user", None))
    st.chat_session_id = s.session_id
    return {"calls": [c.summary() for c in st.calls()], "summary": engine.summary(st), "session_id": s.session_id,
            "scorecard": [{k: r[k] for k in ("rule_id", "label", "item", "weight", "major", "checked_by")}
                          for r in st.scorecard["rules"]]}


@router.get("/calls/{call_id}")
def call_detail(call_id: str, request: Request) -> dict:
    c = _call(call_id)
    s = _session_for(c.call_id, c.session_id, getattr(request.state, "user", None))
    c.session_id = s.session_id
    return engine.detail(c.call_id)


# ---------------------------------------------------------------- 批次品檢
class BatchIn(BaseModel):
    call_ids: list[str] | None = None


def _ev(**kw) -> str:
    return json.dumps(kw, ensure_ascii=False) + "\n"


def _batch(ids: list[str], user: dict | None) -> Iterator[str]:
    from .agent import loop
    from .wealth import audit
    st = get_store()
    if not st.batch_lock.acquire(blocking=False):
        yield _ev(type="error", message="批次品檢正在跑，請稍後")
        yield _ev(type="done", status="error")
        return
    status = "completed"
    try:
        name, uid = request_actor_from(user)
        st.batch.update(status="running", ran_by=name)
        audit.append(name, "qa_batch_run", "service_qa", {"call_ids": ids}, actor_id=uid)
        total = len(ids)
        yield _ev(type="batch_start", total=total, call_ids=ids)
        for n, cid in enumerate(ids, 1):
            c = engine.reset_call(cid, st)
            c.status = "running"
            session = _session_for(cid, "", user)
            c.session_id = session.session_id
            done: set[str] = set()

            def progress(step: str, ok: bool = True) -> str:
                if ok:
                    done.add(step)
                return _ev(type="qa_progress", index=n, total=total, call_id=cid, step=step,
                           label=STEP_LABEL[step], done=ok)

            yield progress("transcript", False)
            msg = (f"品檢 {cid}（批次第 {n}／{total} 通）：get_call → run_scorecard → get_sentiment → "
                   "需要時 add_qa_finding（附原句與時間）→ 有扣分或發現就 draft_coaching。不要送輔導、不要轉法遵。")
            with session.lock:
                try:
                    for ev in loop.run_turn(_bank(), session, msg):
                        t = ev.get("type")
                        if t == "done":
                            if ev.get("status") == "error":
                                status = "error"
                            continue
                        if t == "tool_call" and ev.get("tool") == "draft_coaching":
                            for step in ("findings", "score"):
                                if step not in done:
                                    yield progress(step)
                        yield json.dumps({**ev, "qa_call": cid}, ensure_ascii=False) + "\n"
                        if t == "tool_result" and ev.get("ok"):
                            step = TOOL_STEP.get(ev.get("tool", ""))
                            if step and step not in done and step != "findings":
                                yield progress(step)
                except Exception as exc:  # Agent 掛掉也要把程式步驟做完（demo 穩定優先）
                    status = "error"
                    yield _ev(type="error", message=f"{cid} AI 判讀中斷：{type(exc).__name__}: {exc}", qa_call=cid)
            c = engine.finish(cid, st)
            for step, _ in STEPS:
                if step not in done:
                    yield progress(step)
            yield _ev(type="call_scored", call=c.summary(), summary=engine.summary(st))
        from .wealth.audit import now_text
        st.batch.update(status="done", ran_at=now_text())
        yield _ev(type="batch_done", summary=engine.summary(st))
        yield _ev(type="done", status=status)
    finally:
        if st.batch.get("status") == "running":
            st.batch["status"] = "idle"
        st.batch_lock.release()


def request_actor_from(user: dict | None) -> tuple[str, str | None]:
    from .auth.deps import actor_of
    return actor_of(user, "客服主管（虛構）")


@router.post("/batch/run")
def batch_run(request: Request, body: BatchIn | None = None) -> StreamingResponse:
    st = get_store()
    ids = [c.call_id for c in st.calls()] if not (body and body.call_ids) else [_call(x).call_id for x in body.call_ids]
    return StreamingResponse(_batch(ids, getattr(request.state, "user", None)), media_type="application/x-ndjson")


# ---------------------------------------------------------------- 輔導卡
class CoachingIn(BaseModel):
    items: list[dict[str, Any]] | None = None
    note: str | None = None


@router.patch("/calls/{call_id}/coaching")
def patch_coaching(call_id: str, body: CoachingIn, request: Request) -> dict:
    from .wealth import audit
    c = _call(call_id)
    name, uid = request_actor(request, "客服主管（虛構）")
    try:
        engine.update_coaching(c.call_id, body.items, body.note, name)
    except QAError as exc:
        raise HTTPException(409 if "送出" in str(exc) else 400, str(exc)) from exc
    audit.append(name, "edit_coaching", c.call_id, {"items": len(c.coaching.items) if c.coaching else 0}, actor_id=uid)
    return engine.detail(c.call_id)


@router.post("/calls/{call_id}/coaching/send")
def send_coaching(call_id: str, request: Request) -> StreamingResponse:
    """「送輔導」按鈕：不經模型直接產生 send_coaching 的確認卡（對話紀錄照 tool_use 格式補齊），
    主管在卡片按確認後走 POST /api/actions/{action_id}（loop.resume 執行工具、再讓 Agent 回一句）。"""
    from .agent.session import PendingAction
    from .tools.registry import ToolContext, load_tools
    c = _call(call_id)
    user = getattr(request.state, "user", None)
    session = _session_for(c.call_id, c.session_id, user)
    c.session_id = session.session_id

    def events() -> Iterator[str]:
        if not session.lock.acquire(blocking=False):
            yield _ev(type="error", message="上一個請求還在處理中")
            yield _ev(type="done", status="error")
            return
        try:
            tool = load_tools()["send_coaching"]
            args = {"call_id": c.call_id}
            try:
                card = tool.describe_action(args, ToolContext(store=_bank(), customer_id=c.call_id, session=session))
            except QAError as exc:
                yield _ev(type="error", message=str(exc))
                yield _ev(type="done", status="error")
                return
            text = f"送輔導 {c.call_id}"
            if session.messages and session.messages[-1]["role"] == "user":
                session.messages[-1]["content"] = list(session.messages[-1]["content"]) + [{"type": "text", "text": text}]
            else:
                session.messages.append({"role": "user", "content": [{"type": "text", "text": text}]})
            call_id_ = f"sqa_{uuid.uuid4().hex[:12]}"
            session.messages.append({"role": "assistant", "content": [
                {"type": "text", "text": "主管按了「送輔導」：先跳確認卡。"},
                {"type": "tool_use", "id": call_id_, "name": "send_coaching", "input": args}]})
            action = PendingAction(action_id=uuid.uuid4().hex, call_id=call_id_, tool="send_coaching", input=args, card=card)
            session.call_order, session.results, session.pending = [call_id_], {}, [action]
            yield _ev(type="tool_call", call_id=call_id_, tool="send_coaching", input=args, requires_confirmation=True)
            yield _ev(type="confirmation_required", action_id=action.action_id, call_id=call_id_, tool="send_coaching",
                      input=args, card=card, session_id=session.session_id)
            yield _ev(type="done", status="awaiting_confirmation")
        finally:
            session.lock.release()
    return StreamingResponse(events(), media_type="application/x-ndjson")


# ---------------------------------------------------------------- 轉法遵
class EscalateIn(BaseModel):
    note: str = ""


@router.post("/calls/{call_id}/escalate")
def escalate(call_id: str, request: Request, body: EscalateIn | None = None) -> dict:
    c = _call(call_id)
    try:
        esc = engine.escalate(c.call_id, getattr(request.state, "user", None), request=request,
                              note=(body.note if body else ""))
    except QAError as exc:
        raise HTTPException(409, str(exc)) from exc
    return {"case_id": esc.case_id, "escalation": esc.public(), "call": engine.detail(c.call_id)}


# ---------------------------------------------------------------- 首頁（給 home.py 接）
def _poster(key, kind, title, desc, date, num, unit, cap, bars, link) -> dict:
    return {"key": key, "kind": kind, "title": title, "desc": desc, "date": date, "num": num, "unit": unit,
            "cap": cap, "bars": bars, "link": link}


def _bar(label: str, value: float, display: str) -> dict:
    return {"label": label, "value": value, "display": display}


def poster_callbacks(user: dict, ctx: dict | None = None) -> dict:
    """海報「需回電清單」：客訴風險高的通話（還沒批次品檢時用純程式初檢，不連網、不呼叫模型）。"""
    st = get_store()
    rows = engine.preview(st)
    high = [r for r in rows if r["risk"] == "high"]
    counts = {k: sum(1 for r in rows if r["risk"] == k) for k in ("high", "medium", "low")}
    bars = [_bar("高", counts["high"], f"{counts['high']} 通"), _bar("中", counts["medium"], f"{counts['medium']} 通"),
            _bar("低", counts["low"], f"{counts['low']} 通")]
    tag = "（程式初檢）" if any(r["preview"] for r in rows) else ""
    if not high:
        return _poster("callbacks", "需回電", "今天沒有需要回電的客戶", f"{len(rows)} 通通話客訴風險都不高{tag}。",
                       st.as_of, 0, "通", "客訴風險高", bars, "#/service-qa")
    first = high[0]
    return _poster("callbacks", "需回電", f"{len(high)} 位客戶需要主管回電",
                   f"{first['call_id']} {first['topic']}（{first['agent_name']}）：{'；'.join(first['reasons'])}{tag}。",
                   st.as_of, len(high), "通", "客訴風險高", bars, f"#/service-qa?call={first['call_id']}")


def poster_qa_summary(user: dict, ctx: dict | None = None) -> dict:
    """海報「今日品檢摘要」：平均分數與各項通過率（分數由程式算）。"""
    st = get_store()
    s = engine.summary(st)
    if not s["scored"]:
        rows = engine.preview(st)
        avg = round(sum(r["score"] for r in rows) / len(rows), 1) if rows else 0
        return _poster("qa_summary", "品檢摘要", f"今天 {len(rows)} 通通話待品檢",
                       f"程式初檢平均 {avg} 分；按「批次品檢」加上 AI 判讀與輔導卡。", st.as_of, len(rows), "通",
                       "今日通話", [], "#/service-qa")
    bars = [_bar(p["label"], p["passed"] / p["total"] if p["total"] else 0, f"{p['passed']}/{p['total']}")
            for p in s["pass_rates"]][:4]
    top = "、".join(f"{x['label']} {x['count']} 通" for x in s["top_issues"]) or "沒有扣分"
    return _poster("qa_summary", "品檢摘要", f"今日平均 {s['avg_score']} 分（{s['scored']} 通）", f"常見問題：{top}。",
                   st.as_of, s["avg_score"] or 0, "分", "各項通過率", bars, "#/service-qa")


POSTERS = {"callbacks": poster_callbacks, "qa_summary": poster_qa_summary}
POSTER_FALLBACK = {"callbacks": ("需回電", "目前沒有需要回電的客戶", "通", "service-qa"),
                   "qa_summary": ("品檢摘要", "目前沒有品檢資料", "分", "service-qa")}


def home_posters(user: dict) -> dict:
    return {k: fn(user, {}) for k, fn in POSTERS.items()}


def home_todos(user: dict) -> list[dict]:
    """客服主管的待辦：需回電、輔導卡草稿未送、不當推銷未轉法遵。"""
    st = get_store()
    out = []
    for r in engine.preview(st):
        if r["risk"] == "high":
            out.append({"title": f"{r['call_id']} {r['topic']} 需要回電", "sub": "；".join(r["reasons"]),
                        "link": f"#/service-qa?call={r['call_id']}"})
    for c in st.calls():
        if c.coaching and c.coaching.status == "draft":
            out.append({"title": f"{c.call_id} 的輔導卡還沒送", "sub": f"{c.agent_name}・{len(c.coaching.items)} 項",
                        "link": f"#/service-qa?call={c.call_id}"})
        if c.summary()["has_misselling"] and c.escalation is None:
            out.append({"title": f"{c.call_id} 有不當推銷，還沒轉法遵", "sub": f"{c.agent_name}・{c.topic}",
                        "link": f"#/service-qa?call={c.call_id}"})
    return out
