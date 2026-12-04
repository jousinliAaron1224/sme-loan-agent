"""FastAPI 入口：/api/* 路由，加上兩個網站的靜態檔：/staff 後台、/ 官網（同一個 port 3300；F-226）。"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Iterator

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .agent import loop
from .agent.session import SessionManager
from .api_auth import router as auth_router
from .api_cloud import clear_uploads, router as cloud_router
from .api_home import router as home_router
from .api_compliance import router as compliance_router
from .api_service_qa import router as service_qa_router
from .api_research import router as research_router
from .api_marketing import router as marketing_router
from .partner.api import router as partner_router
from .api_guide import router as guide_router, staff_router as guide_staff_router
from .api_credit import router as credit_router
from .guided.api import router as guided_router
from .intake.api import router as intake_router
from .auth.deps import ensure_workflow, request_actor, require_login, require_roles
from .auth.roles import WEALTH_REVIEW_ROLES
from .bank.store import BankError, BankStore
from .config import load_settings
from .kb.loader import KBFormatError
from .kb.search import get_kb
from .llm.gateway import get_gateway
from .llm.types import LLMError
from .tools.registry import load_tools
from .workflows import WORKFLOWS, get_workflow

settings = load_settings()
store = BankStore(settings.data_dir)
sessions = SessionManager()
try:
    get_kb()  # 啟動時就載入 data/kb 並建索引（F-11），第一題不用等
except (KBFormatError, OSError) as exc:  # 文件格式錯不讓整個服務起不來（demo 穩定優先）；搜尋時會回錯誤
    print(f"[kb] 知識庫載入失敗：{exc}", flush=True)

# 鐵律 17：全站驗證統一在這裡（GET /api/health、POST /api/auth/login 除外），通過後使用者放 request.state.user
app = FastAPI(title="banking-agent-hackathon", version="0.1.0", dependencies=[Depends(require_login)])
app.include_router(auth_router)  # 帳號 API（F-82～F-88）
app.include_router(cloud_router)  # 上傳與 AWS 狀態 API（F-30～F-35）
app.include_router(credit_router)  # 流程 A 授信報告 API（F-50～F-70）
app.include_router(home_router)  # 首頁 API（F-89）
app.include_router(compliance_router)  # 流程 C 法遵檢核 API（F-100～F-116）
app.include_router(service_qa_router)  # 流程 F 客服品質 API（F-190～F-198）
app.include_router(research_router)  # 流程 E 投研報告 API（F-160～F-174）
app.include_router(marketing_router)  # 流程 D 行銷企劃 API（F-130～F-143）
app.include_router(guide_router)  # 官網 AI 小幫手（/api/public/guide/*，不用登入；README 第 22 節）
app.include_router(guide_staff_router)  # 後台留言單（/api/guide/*，F-274）
app.include_router(guided_router)  # 後台引導式工作頁共用 API（F-284，/api/{module}/guided/*）
app.include_router(intake_router)  # 後台收件（企業端送件 → 行員推進節點，/api/intake/*，交接 #2）
app.include_router(partner_router)  # 客戶端（組員程式照抄，/api/partner/*，不用行員登入；README 第 19 節）


class SessionIn(BaseModel):
    customer_id: str
    workflow_id: str | None = None   # F-19：不帶 = retail_demo


class ChatIn(BaseModel):
    session_id: str
    message: str


class DecisionIn(BaseModel):
    session_id: str
    approve: bool
    edits: dict | None = None   # F-31 核對卡：理專改過的值


def _stream(session, make_events) -> StreamingResponse:
    """把事件逐行（NDJSON）串流給前端。同一個 session 同時只處理一個請求。"""
    def body() -> Iterator[str]:
        if not session.lock.acquire(blocking=False):
            yield json.dumps({"type": "error", "message": "上一個請求還在處理中"}, ensure_ascii=False) + "\n"
            yield json.dumps({"type": "done", "status": "error"}) + "\n"
            return
        try:
            for event in make_events():
                yield json.dumps(event, ensure_ascii=False) + "\n"
        finally:
            session.lock.release()
    return StreamingResponse(body(), media_type="application/x-ndjson")


def _session(session_id: str):
    session = sessions.get(session_id)
    if session is None:
        raise HTTPException(404, "session 不存在（可能已重置），請重新整理頁面")
    return session


@app.get("/api/health")
def health() -> dict:
    try:
        gw = get_gateway()
        provider, model, error = gw.provider_name, gw.model, None
    except LLMError as exc:
        provider, model, error = settings.llm_provider, "", str(exc)
    return {"status": "ok", "llm_provider": provider, "model": model, "llm_error": error,
            "as_of": store.as_of.isoformat(), "tools": list(load_tools())}


@app.get("/api/customers")
def customers() -> list[dict]:
    return [{"customer_id": c["customer_id"], "type": c["type"], "name": c["name"],
             "subtitle": c.get("industry") or c.get("occupation", "")} for c in store.list_customers()]


@app.get("/api/customers/{customer_id}")
def customer_detail(customer_id: str) -> dict:
    try:
        c = store.get_customer(customer_id)
    except BankError as exc:
        raise HTTPException(404, str(exc))
    return {"customer": c, "accounts": store.accounts_for(customer_id), "loans": store.loans_for(customer_id)}


@app.get("/api/workflows")
def workflows() -> list[dict]:
    """F-19：流程清單。"""
    return [w.public() for w in WORKFLOWS.values()]


def _check_customer(workflow_id: str, customer_id: str) -> None:
    if workflow_id == "research_report":  # 流程 E：customer_id 放報告編號，不是客戶
        return
    if workflow_id == "kb_assistant":  # 知識庫助理不針對客戶（F-243）
        return
    if workflow_id == "credit_memo":  # 流程 A：customer_id 放案號（CR-001…）
        from .credit.store import CreditError, get_credit_store
        try:
            get_credit_store().case(customer_id)
        except CreditError as exc:
            raise HTTPException(404, str(exc))
        return
    if workflow_id == "wealth_proposal":
        from .wealth.store import WealthError, get_wealth_store
        try:
            get_wealth_store().client(customer_id)
        except WealthError as exc:
            raise HTTPException(404, str(exc))
        return
    try:
        store.get_customer(customer_id)
    except BankError as exc:
        raise HTTPException(404, str(exc))


@app.post("/api/sessions")
def create_session(body: SessionIn, request: Request) -> dict:
    try:
        workflow = get_workflow(body.workflow_id)
    except KeyError:
        raise HTTPException(404, f"沒有這個流程：{body.workflow_id}")
    ensure_workflow(request, workflow.workflow_id)  # F-85：角色不能用這個流程 → 403（沒給 workflow_id 的預設流程也檢查）
    _check_customer(workflow.workflow_id, body.customer_id)
    session = sessions.create(body.customer_id, workflow.workflow_id)
    session.actor = getattr(request.state, "user", None)  # F-94：工具（送出覆核／送審）寫稽核用
    return {"session_id": session.session_id, "workflow_id": workflow.workflow_id}


@app.post("/api/chat")
def chat(body: ChatIn, request: Request) -> StreamingResponse:
    if not body.message.strip():
        raise HTTPException(400, "訊息是空的")
    session = _session(body.session_id)
    session.actor = getattr(request.state, "user", None)
    return _stream(session, lambda: loop.run_turn(store, session, body.message.strip()))


@app.post("/api/actions/{action_id}")
def decide(action_id: str, body: DecisionIn, request: Request) -> StreamingResponse:
    session = _session(body.session_id)
    session.actor = getattr(request.state, "user", None)
    from .api_compliance import check_action_role
    check_action_role(session, action_id, body.approve, session.actor)  # 鐵律 20：法遵簽署只給法遵主管（T-HN-080）
    from .api_service_qa import check_action_role as sqa_check
    sqa_check(session, action_id, body.approve, session.actor)  # 鐵律 27：送輔導只給客服主管
    from .api_marketing import check_action_role as mk_check
    mk_check(session, action_id, body.approve, session.actor)  # 核准企劃、派發只給行銷主管
    return _stream(session, lambda: loop.resume(store, session, action_id, body.approve, body.edits))


def _doc_meta(kb, d) -> dict:
    return {"doc_id": d.doc_id, "title": d.title, "category": d.category, "audience": d.audience,
            "version": d.version, "effective_date": d.effective_date,
            "passages": sum(1 for p in kb.passages if p.doc_id == d.doc_id)}


@app.get("/api/kb/docs")
def kb_docs() -> list[dict]:
    """F-17：知識庫文件清單（只讀）。"""
    kb = get_kb()
    return [_doc_meta(kb, d) for d in kb.documents]


@app.get("/api/kb/docs/{doc_id}")
def kb_doc(doc_id: str) -> dict:
    """F-17：一份文件的全文與段落清單（段落 id 對得上回覆裡的出處）。"""
    kb = get_kb()
    doc = next((d for d in kb.documents if d.doc_id == doc_id), None)
    if doc is None:
        raise HTTPException(404, f"沒有這份文件：{doc_id}")
    passages = [{"id": p.id, "section": p.public()["section"]} for p in kb.passages if p.doc_id == doc_id]
    return {**_doc_meta(kb, doc), "body": doc.body, "passage_list": passages}


# ---- 流程 B：理專工作台（F-21、F-24、F-26） ----

class SectionIn(BaseModel):
    text: str
    addresses: list[str] | None = None


def _wealth():
    from .wealth.store import get_wealth_store
    return get_wealth_store()


def _client_row(ws, c: dict) -> dict:
    from .wealth.workbench import age_of
    import datetime as _dt
    as_of = str(ws.as_of)
    age = age_of(c["birth_date"], as_of)
    expires = str(c["kyc"]["expires_on"])
    days_left = (_dt.date.fromisoformat(expires) - _dt.date.fromisoformat(as_of)).days
    status = "expired" if days_left < 0 else ("expiring" if days_left <= 30 else "valid")
    return {"customer_id": c["customer_id"], "name": c["name"], "age": age,
            "is_elderly": age >= ws.policy["elderly_age"], "risk_profile": c["kyc"]["risk_profile"],
            "kyc_expires_on": expires, "kyc_status": status, "kyc_days_left": days_left,
            "investable_assets": c["investable_assets"], "objective": c["kyc"].get("objective", "")}


@app.get("/api/wealth/clients")
def wealth_clients(request: Request) -> list[dict]:
    ws = _wealth()
    clients = ws.clients()
    user = getattr(request.state, "user", None) or {}
    if user.get("role") == "advisor":  # F-85：理專只看 advisors.json 裡自己的客戶
        mine = next((a.get("client_ids", []) for a in ws.advisors() if a.get("advisor_id") == user.get("user_id")), [])
        clients = [c for c in clients if c["customer_id"] in mine]
    return [_client_row(ws, c) for c in clients]


@app.get("/api/wealth/clients/{customer_id}")
def wealth_client(customer_id: str) -> dict:
    from .wealth.store import WealthError
    ws = _wealth()
    try:
        c = ws.client(customer_id)
    except WealthError as exc:
        raise HTTPException(404, str(exc))
    return {"client": c, "summary": _client_row(ws, c), "holdings": ws.holdings(customer_id)}


@app.get("/api/wealth/products")
def wealth_products() -> list[dict]:
    return _wealth().products()


def _proposal_session(proposal_id: str):
    session = sessions.find_proposal(proposal_id)
    if session is None:
        raise HTTPException(404, f"沒有這份建議書：{proposal_id}")
    return session


@app.get("/api/proposals/{proposal_id}")
def get_proposal(proposal_id: str) -> dict:
    p = _proposal_session(proposal_id).proposal
    p.refresh_generated(_wealth())
    return p.public()


@app.patch("/api/proposals/{proposal_id}/sections/{section_id}")
def patch_section(proposal_id: str, section_id: str, body: SectionIn, request: Request) -> dict:
    """理專直接改建議書文字 → 重跑這段的檢查與整份合規檢查（F-26、T-HN-028）。"""
    from .tools.check_compliance import run_check
    from .tools.write_section import apply_text
    from .wealth.proposal import WRITABLE
    from .wealth.workbench import age_of
    session = _proposal_session(proposal_id)
    p = session.proposal
    if section_id not in WRITABLE:
        raise HTTPException(400, f"這一段不能改：{section_id}")
    if p.locked:
        raise HTTPException(409, "建議書已送出，已鎖定")
    ws = _wealth()
    if not session.lock.acquire(blocking=False):
        raise HTTPException(409, "Agent 正在處理這份建議書，請稍後再改")
    try:
        section = p.sections[section_id]
        saved = apply_text(p, ws, section_id, body.text,
                           body.addresses if body.addresses is not None else section.addresses, "advisor")
        check = None
        if p.recommended_plan_id:
            client = ws.client(p.customer_id)
            check = run_check(p, ws, client, age_of(client["birth_date"], str(ws.as_of)), p.recommended_plan_id)
        p.refresh_generated(ws)
        from .wealth import audit
        from .wealth.workbench import ADVISOR_NAME
        name, uid = request_actor(request, ADVISOR_NAME)
        audit.append(name, "edit_section", p.proposal_id,
                     {"section_id": section_id, "check_round": (check or {}).get("round"),
                      "block_count": (check or {}).get("block_count")}, actor_id=uid)
        return {"section": saved, "compliance": check, "proposal": p.public()}
    finally:
        session.lock.release()


REVIEWER_NAME = "林主管"


class ReviewIn(BaseModel):
    decision: str          # approve／return
    comment: str = ""


def _queue_row(p) -> dict:
    plan = p.plans.get(p.recommended_plan_id) or {}
    prr = plan.get("prr")
    check = p.latest_check or {}
    return {"proposal_id": p.proposal_id, "customer_id": p.customer_id, "client_name": p.client_name,
            "advisor_name": p.advisor_name, "status": p.status, "status_label": p.public()["status_label"],
            "submitted_at": p.review.get("submitted_at", ""), "plan_name": plan.get("name", ""),
            "prr": prr.get("prr") if isinstance(prr, dict) else prr,
            "block_count": check.get("block_count"), "warn_count": check.get("warn_count"),
            "warns": check.get("warns", [])}


@app.get("/api/review/queue", dependencies=[Depends(require_roles(*WEALTH_REVIEW_ROLES))])
def review_queue() -> list[dict]:
    """F-28 主管覆核清單：已送出、已核准、已退回的建議書（草稿不列），待覆核排前面。"""
    rows = [_queue_row(p) for p in sessions.proposals() if p.status != "draft" and getattr(p, "kind", "") != "credit"]
    return sorted(rows, key=lambda r: (r["status"] != "pending_review", r["submitted_at"]), reverse=False)


@app.post("/api/proposals/{proposal_id}/review", dependencies=[Depends(require_roles(*WEALTH_REVIEW_ROLES))])
def review_proposal(proposal_id: str, body: ReviewIn, request: Request) -> dict:
    """F-28 主管核准或退回（退回一定要有意見）；寫進稽核紀錄。退回後建議書解鎖，意見顯示給理專與 Agent。"""
    from .wealth import audit
    session = _proposal_session(proposal_id)
    p = session.proposal
    if getattr(p, "kind", "") == "credit":
        raise HTTPException(404, "授信報告由審查部決定：POST /api/credit/reports/{id}/decision")
    if body.decision not in ("approve", "return"):
        raise HTTPException(400, "decision 只能是 approve 或 return")
    comment = body.comment.strip()
    if body.decision == "return" and not comment:
        raise HTTPException(400, "退回一定要寫意見")
    if p.status != "pending_review":
        raise HTTPException(409, f"這份建議書目前是「{p.public()['status_label']}」，不是待覆核")
    if not session.lock.acquire(blocking=False):
        raise HTTPException(409, "這份建議書正在處理中，請稍後再試")
    try:
        name, uid = request_actor(request, REVIEWER_NAME)
        decision = {"decision": body.decision, "comment": comment, "reviewer": name,
                    "reviewed_at": audit.now_text()}
        p.status = "approved" if body.decision == "approve" else "returned"
        p.review = {**p.review, **decision}
        p.review_history.append(dict(decision))
        audit.append(name, body.decision, p.proposal_id, {"comment": comment}, actor_id=uid)
        p.refresh_generated(_wealth())
        return {"proposal": p.public(), "audit": audit.entries(p.proposal_id)}
    finally:
        session.lock.release()


@app.get("/api/proposals/{proposal_id}/audit")
def proposal_audit(proposal_id: str) -> list[dict]:
    from .wealth import audit
    _proposal_session(proposal_id)
    return audit.entries(proposal_id)


@app.post("/api/reset")
def reset() -> dict:
    """F-08：假資料回到種子狀態、清空所有對話。"""
    store.reload()
    sessions.clear()
    clear_uploads()  # 上傳暫存檔一起刪（T-HN-037）
    from .api_compliance import reset as reset_compliance
    reset_compliance()  # 流程 C 的案件、版本、法規分析回到初始
    from .api_service_qa import reset as reset_sqa
    reset_sqa()  # 流程 F 的品檢結果回到初始
    from .api_research import reset as reset_research
    reset_research()  # 流程 E 的報告回到初始、執行時加入知識庫的月報移除
    from .api_marketing import reset as reset_marketing
    reset_marketing()  # 流程 D 的活動、名單、任務回到初始
    from .partner.api import reset as partner_reset
    partner_reset()  # 客戶端的示範客戶狀態回到初始
    from .api_guide import reset as reset_guide
    reset_guide()  # 小幫手的對話與 IP 計數（留言單只增不改，不清）
    from .guided.engine import reset_all as reset_guided
    reset_guided()  # 後台引導式工作頁的進度
    from .intake.api import reset as reset_intake
    reset_intake()  # 後台收件案件（轉授信審查加進流程 A 的案件一併拿掉）
    return {"status": "reset", "as_of": store.as_of.isoformat()}


SITE_ROUTE_NAMES = ("staff_redirect", "api_not_found", "staff", "web")  # mount_sites 加的路由（測試會拿掉重掛）


def _notice_page(home: str, title: str, hint: str):
    """某一個網站沒 build 時的說明頁（鐵律 31：只影響那個路徑，另一邊與 API 照常）；只有首頁回說明，其他路徑 404。"""
    page = HTMLResponse(f"<!doctype html><meta charset='utf-8'><title>{title}</title>"
                        f"<h1>{title}</h1><p>{hint}</p><p>API 正常執行中：<a href='/api/health'>/api/health</a></p>")

    async def asgi(scope, receive, send):
        hit = scope["path"] in (home, home + "index.html")
        await (page if hit else PlainTextResponse("Not Found", status_code=404))(scope, receive, send)
    return asgi


async def _api_not_found(scope, receive, send):
    """沒有對應路由的 /api/*：回 404 JSON，不讓官網的靜態檔接走（T-HN-134）。"""
    await JSONResponse({"detail": "Not Found"}, status_code=404)(scope, receive, send)


def mount_sites(target: FastAPI, staff_dir: Path, web_dir: Path) -> None:
    """F-226：掛兩個網站。順序：/api/*（已經註冊的路由）→ /api 其餘 404 → /staff（後台）→ /（官網）。"""
    def staff_redirect(request: Request) -> RedirectResponse:
        q = request.url.query
        return RedirectResponse("/staff/" + (f"?{q}" if q else ""), status_code=307)

    target.add_api_route("/staff", staff_redirect, methods=["GET"], include_in_schema=False, name="staff_redirect")
    target.mount("/api", _api_not_found, name="api_not_found")
    if staff_dir.is_dir():
        target.mount("/staff", StaticFiles(directory=staff_dir, html=True), name="staff")
    else:
        target.mount("/staff", _notice_page("/staff/", "後台尚未 build", "請在 frontend/ 跑 <code>npm run build</code>，"
                                            "或用 docker compose 啟動；開發時跑 <code>npm run dev</code>。"), name="staff")
    if web_dir.is_dir():
        target.mount("/", StaticFiles(directory=web_dir, html=True), name="web")
    else:
        target.mount("/", _notice_page("/", "官網尚未 build", "請在 web/ 跑 <code>npm run build</code>，"
                                       "或用 docker compose 啟動；後台在 <a href='/staff/'>/staff/</a>。"), name="web")


mount_sites(app, settings.staff_static_dir, settings.web_static_dir)
