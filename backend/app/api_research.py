"""流程 E 的 API（F-160、F-166～F-172，README 第 17 節）。整個 router 限研究角色（RESEARCH_ROLES；其他角色 403），
發布確認限研究主管（RESEARCH_PUBLISH_ROLES）。報告正本在 research.store（E1），工作狀態在 tools.research_workbench。

按鈕驅動：「AI 起草」「送主管發布」走 Agent（NDJSON 串流，事件同 /api/chat，另有 report_progress、section_updated、
house_view_updated、check_result、review_questions）；「AI 審稿」「產生客戶版」「檢查」直接呼叫工具邏輯回 JSON。
主代理要接：main.py include_router、/api/reset 呼叫 reset()、首頁海報用 home_posters(user)／announcements()。
"""
from __future__ import annotations

from typing import Iterator

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from .auth.deps import request_actor, require_roles
from .auth.roles import RESEARCH_PUBLISH_ROLES, RESEARCH_ROLES
from .bank.store import BankError
from .tools import research_workbench as rw

router = APIRouter(prefix="/api/research", dependencies=[Depends(require_roles(*RESEARCH_ROLES))])
DRAFT_MESSAGE = "請起草 {report_id} 市場月報（資料基準日 {as_of}）"
PUBLISH_MESSAGE = "請送主管發布 {report_id}"


def _report(report_id: str, create: bool = False):
    try:
        r = rw.get_report(report_id, create=create)
    except BankError as exc:
        raise HTTPException(404, str(exc))
    if r is None:
        raise HTTPException(404, f"沒有這份報告：{report_id}")
    return r


def _editable(r) -> None:
    if r.locked or r.status == "published":
        raise HTTPException(409, f"{r.report_id} 已發布，已鎖定")


def _session(r, request: Request):
    from .main import sessions
    s = sessions.get(r.session_id) if r.session_id else None
    if s is None:
        s = sessions.create(r.report_id, "research_report")
        r.session_id = s.session_id
    s.actor = getattr(request.state, "user", None)
    return s


def _locked_call(r, request: Request, fn):
    """Agent 正在跑這份報告時，按鈕動作回 409（同流程 A 的 session 鎖）。"""
    s = _session(r, request)
    if not s.lock.acquire(blocking=False):
        raise HTTPException(409, "Agent 正在處理這份報告，請稍後再試")
    try:
        return fn()
    except BankError as exc:
        raise HTTPException(409, str(exc))
    finally:
        s.lock.release()


def _agent_stream(r, request: Request, make: "callable"):
    from .main import _stream
    s = _session(r, request)

    def events() -> Iterator[dict]:
        for e in make(s):
            if e.get("type") == "confirmation_required" and e.get("tool") == "publish_report":
                rw.extra(r)["publish_request"] = {"action_id": e["action_id"], "session_id": s.session_id, "card": e["card"],
                                                  "requested_by": (s.actor or {}).get("name", ""), "requested_at": rw.now_text()}
                rw.refresh_status(r)
                e = {**e, "report_id": r.report_id}
            if e.get("type") == "done" and r.last_check and not r.last_check.get("block_count") and rw.extra(r)["progress"].get(7):
                rw.extra(r)["progress"][8] = True
                yield rw.progress_event(r, 8)
                yield {"type": "section_updated", "report_id": r.report_id, "section_ids": [], "report": rw.public(r)}
            yield e
    return _stream(s, events)


# ---------------------------------------------------------------- 清單與明細
@router.get("/reports")
def reports() -> list[dict]:
    out = []
    for r in rw.rstore().reports():
        if r.report_id in rw.EXTRA:
            rw.refresh_status(r)
        out.append(r.summary())
    return out


class NewReportIn(BaseModel):
    as_of: str | None = None
    kind: str = "monthly"


@router.post("/reports")
def new_report(body: NewReportIn, request: Request) -> dict:
    """＋ 新報告：同一期還沒發布就回現有那份。"""
    from .research.store import ResearchError
    st = rw.rstore()
    user = getattr(request.state, "user", None) or {}
    try:
        r = st.create_report(as_of=body.as_of, author=user.get("name", ""), author_id=user.get("user_id", ""), kind=body.kind)
    except ResearchError as exc:
        raise HTTPException(409, str(exc))
    return rw.public(rw.get_report(r.report_id))


@router.get("/reports/{report_id}")
def get_report(report_id: str) -> dict:
    r = _report(report_id, create=False)
    if r.status != "published":
        r = _report(report_id, create=True)
        rw.sync_compliance(r)
        return rw.public(r)
    return r.public()


@router.get("/reports/{report_id}/data")
def report_data(report_id: str) -> dict:
    """右欄「資料」：市場快照、顯著變動、新聞、總經、上月觀點（純程式，不經模型）。"""
    from .research.moves import detect_moves
    from .research.snapshot import get_market_snapshot
    r = _report(report_id)
    st = rw.rstore()
    snap = get_market_snapshot(r.as_of, st)
    moves = detect_moves(r.as_of, st)
    cited = {i for s in r.sections for i in rw.cited_ids(s.fact_text + s.view_text)}
    news = [{**n, "cited": n["news_id"] in cited} for n in st.news(date_to=r.as_of)]
    return {"as_of": r.as_of, "snapshot": {k: v for k, v in snap.items() if k != "facts"},
            "moves": moves["moves"], "news": news, "macro": st.macro(), "house_view_prev": st.house_view_prev()}


# ---------------------------------------------------------------- Agent（串流）
@router.post("/reports/{report_id}/draft")
def draft(report_id: str, request: Request):
    """「AI 起草」：Agent 跑完整劇本（快照 → 變動 → 新聞總經 → 圖表 → 觀點表 → 撰寫 → 檢查），NDJSON。"""
    from .agent import loop
    from .main import store
    r = _report(report_id, create=True)
    _editable(r)
    msg = DRAFT_MESSAGE.format(report_id=r.report_id, as_of=r.as_of)
    return _agent_stream(r, request, lambda s: loop.run_turn(store, s, msg))


class ChatIn(BaseModel):
    message: str


@router.post("/reports/{report_id}/chat")
def chat(report_id: str, body: ChatIn, request: Request):
    """右下角「問 AI」：跟同一個 session 對話（也可以直接用 /api/chat 帶 report.session_id）。"""
    from .agent import loop
    from .main import store
    if not body.message.strip():
        raise HTTPException(400, "訊息是空的")
    r = _report(report_id, create=True)
    return _agent_stream(r, request, lambda s: loop.run_turn(store, s, body.message.strip()))


@router.post("/reports/{report_id}/publish")
def request_publish(report_id: str, request: Request):
    """「送主管發布」：Agent 呼叫 publish_report → 確認卡（confirmation_required，附 report_id）。條件不符時 Agent 會說明原因。"""
    from .agent import loop
    from .main import store
    r = _report(report_id)
    _editable(r)
    msg = PUBLISH_MESSAGE.format(report_id=r.report_id)
    return _agent_stream(r, request, lambda s: loop.run_turn(store, s, msg))


class PublishDecisionIn(BaseModel):
    approve: bool
    comment: str = ""


@router.post("/reports/{report_id}/publish/decision", dependencies=[Depends(require_roles(*RESEARCH_PUBLISH_ROLES))])
def publish_decision(report_id: str, body: PublishDecisionIn, request: Request):
    """研究主管在確認卡按確認／取消（研究員 → 403）。NDJSON，同 /api/actions。"""
    from .agent import loop
    from .main import store
    r = _report(report_id)
    req = rw.extra(r).get("publish_request")
    if not req or not rw.publish_pending(r):
        raise HTTPException(409, "目前沒有待確認的發布請求；請研究員先按「送主管發布」")
    if not body.approve:
        from .wealth import audit
        name, uid = request_actor(request, "研究主管")
        audit.append(name, "publish_cancel", r.report_id, {"comment": body.comment}, actor_id=uid)
    return _agent_stream(r, request, lambda s: loop.resume(store, s, req["action_id"], body.approve))


# ---------------------------------------------------------------- 按鈕（JSON）
class SectionIn(BaseModel):
    fact_text: str | None = None
    view_text: str | None = None


@router.patch("/reports/{report_id}/sections/{section_id}")
def patch_section(report_id: str, section_id: str, body: SectionIn, request: Request) -> dict:
    """研究員改段落 → 同一個段落檢查（有問題照存、標 problems）；之後要重跑檢查才能送發布。"""
    from .wealth import audit
    r = _report(report_id)
    _editable(r)

    def run():
        saved = rw.apply_section(r, section_id, body.fact_text, body.view_text, "human")
        if saved["status"] == "rejected":
            raise HTTPException(400, saved["problems"][0]["message"])
        name, uid = request_actor(request, r.author or "研究員")
        audit.append(name, "edit_section", r.report_id, {"section_id": section_id}, actor_id=uid)
        return {"section": saved, "report": rw.public(r)}
    return _locked_call(r, request, run)


class HouseViewIn(BaseModel):
    views: list[dict]


@router.put("/reports/{report_id}/house-view")
def put_house_view(report_id: str, body: HouseViewIn, request: Request) -> dict:
    """「改觀點」：[{asset_class, view, reason, evidence}]；證據 ID 不存在 → 400。"""
    r = _report(report_id)
    _editable(r)

    def run():
        try:
            res = rw.apply_house_view(r, body.views, "human")
        except BankError as exc:
            raise HTTPException(400, str(exc))
        return {**res, "report": rw.public(r)}
    return _locked_call(r, request, run)


@router.post("/reports/{report_id}/check")
def check(report_id: str, request: Request) -> dict:
    r = _report(report_id)
    _editable(r)
    return _locked_call(r, request, lambda: {"result": rw.run_check(r, "advisor"), "report": rw.public(r)})


@router.post("/reports/{report_id}/review")
def review(report_id: str, request: Request) -> dict:
    """「AI 審稿」：審稿員（唯讀、不帶工具）出題。回 {status, run, source, model, fallback, questions, high_count, report}。"""
    from .tools.request_research_review import review as run_review
    r = _report(report_id)
    return _locked_call(r, request, lambda: {**run_review(r), "report": rw.public(r)})


class AnswerIn(BaseModel):
    answer: str


@router.post("/reports/{report_id}/review/{q_id}/answer")
def answer(report_id: str, q_id: str, body: AnswerIn, request: Request) -> dict:
    """研究員回覆審稿員一題（只有這條路能回覆）→ status＝resolved、寫稽核。"""
    from .wealth import audit
    r = _report(report_id)
    _editable(r)
    text = body.answer.strip()
    if not text:
        raise HTTPException(400, "回覆不能是空的")
    q = next((x for x in r.review_questions if x.q_id == q_id), None)
    if q is None:
        raise HTTPException(404, f"沒有這一題：{q_id}")
    q.reply, q.status = text, "resolved"
    name, uid = request_actor(request, r.author or "研究員")
    audit.append(name, "answer_review", r.report_id, {"q_id": q_id, "severity": q.severity}, actor_id=uid)
    return {"question": q.public(), "report": rw.public(r)}


@router.post("/reports/{report_id}/client")
def client_version(report_id: str, request: Request) -> dict:
    """「產生客戶版」：產生 client_sections、客戶版檢查、送流程 C（source_workflow=research_report）。"""
    from .tools.make_client_version import make_client
    r = _report(report_id)
    return _locked_call(r, request, lambda: {**make_client(r, getattr(request.state, "user", None)), "report": rw.public(r)})


@router.post("/reports/{report_id}/compliance/sync")
def compliance_sync(report_id: str) -> dict:
    r = _report(report_id)
    return {"compliance": rw.sync_compliance(r), "report": rw.public(r)}


@router.get("/reports/{report_id}/audit")
def report_audit(report_id: str) -> list[dict]:
    from .wealth import audit
    _report(report_id)
    return audit.entries(report_id)


# ---------------------------------------------------------------- 給主代理接的函式
def reset() -> None:
    """重置 Demo：報告回到 data/research/、清工作狀態、知識庫移除已發布的月報（F-172）。"""
    from .kb.search import clear_runtime_documents
    from .research.store import reset as reset_store
    rw.reset_extra()
    reset_store()
    clear_runtime_documents()


def announcements() -> list[dict]:
    """首頁「最新公告」要加的已發布月報（新的在前）：[{doc_id, title, effective_date, kind, published_at}]。"""
    try:
        rows = rw.rstore().published_reports()
    except Exception:  # noqa: BLE001 — 首頁不能因此壞掉（鐵律 19）
        return []
    return [{"doc_id": r.report_id, "title": f"研究部 {r.title}", "effective_date": r.as_of, "kind": "research",
             "published_at": r.published_at} for r in sorted(rows, key=lambda x: x.published_at or x.as_of, reverse=True)]


def home_posters(user: dict) -> dict[str, dict]:
    """首頁海報 market_moves、report_pending、report_status（純程式，不呼叫模型）。形狀同 home._poster。"""
    from .home import _bar, _module_link, _poster
    role = (user or {}).get("role", "researcher")
    out: dict[str, dict] = {}
    try:
        from .research.moves import detect_moves
        st = rw.rstore()
        mv = detect_moves(st.as_of, st)["moves"]
        bars = [_bar(m["label"].split(" ")[0], abs(m.get("z") or 0), f"{m.get('z') or 0:+.2f}σ") for m in mv if m.get("z") is not None][:4]
        out["market_moves"] = _poster("market_moves", "顯著變動", f"本月 {len(mv)} 個顯著變動" if mv else "本月沒有顯著變動",
                                      "；".join(m["label"] for m in mv[:2]), st.as_of, len(mv), "個",
                                      f"偏離過去 {st.policy.get('lookback_months', 60)} 個月 {st.policy.get('move_sigma', 2)}σ", bars,
                                      _module_link(role, "research"))
        reps = st.reports()
        cur = next((r for r in reps if r.status != "published"), reps[0] if reps else None)
        if cur is not None:
            if cur.report_id in rw.EXTRA:
                rw.refresh_status(cur)
            label = cur.summary()["status_label"]
            steps = rw.extra(cur)["progress"] if cur.report_id in rw.EXTRA else {}
            done = sum(1 for v in steps.values() if v)
            out["report_status"] = _poster("report_status", "本月報告進度", f"{cur.report_id} {label}", cur.title, cur.as_of,
                                           done, "/8 步", "AI 起草進度", [_bar(lb, 1 if steps.get(i) else 0, "✓" if steps.get(i) else "—")
                                                                       for i, lb in enumerate(rw.PROGRESS_STEPS, 1)][:4],
                                           _module_link(role, "research", report=cur.report_id))
        pend = [r for r in reps if r.status == "pending_publish"]
        out["report_pending"] = _poster("report_pending", "待發布", f"{len(pend)} 份月報待發布" if pend else "目前沒有待發布的月報",
                                        "、".join(r.report_id for r in pend), st.as_of, len(pend), "份", "研究主管確認後發布", [],
                                        _module_link(role, "research", report=pend[0].report_id if pend else ""))
    except Exception:  # noqa: BLE001
        pass
    return out
