"""流程 C 法遵檢核的 API（README 15.8.2；路徑與回應形狀照 frontend/src/api.ts 的 cp* 函式）。

權限（鐵律 17，後端檢查）：全部要登入；`COMPLIANCE_ROLES`（法遵專員、法遵主管、管理員）才能用，
例外是 POST /reviews（送審，登入就可以）與 GET /notices（登入就可以）。
「AI 初審」「分析衝擊」「送主管核決」「產生通報單」都回 NDJSON（同 /api/chat），由 Agent 迴圈跑；後兩者讓 Agent
呼叫 submit_opinion／create_notice 跳確認卡，主管在 /api/actions/{id} 按確認——main.py 在 decide 前呼叫
`check_action_role()`：不是 COMPLIANCE_SIGN_ROLES 就 403（T-HN-080）。
錯誤：不採納沒填理由、選的結論跟建議不同沒寫意見 → 400；已核決鎖定後改發現、改版本 → 409。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from .auth.deps import api_error, ensure_workflow, request_actor, require_roles
from .auth.roles import COMPLIANCE_ROLES, COMPLIANCE_SIGN_ROLES, role_name

router = APIRouter(prefix="/api/compliance")
CP = [Depends(require_roles(*COMPLIANCE_ROLES))]
SIGN_TOOLS = ("submit_opinion", "create_notice")
OFFICER = "法遵專員（虛構）"


def _cc():
    from .tools import _compliance_common as cc
    return cc


def _store():
    return _cc().cp_store()


def _sessions():
    from .main import sessions
    return sessions


def _case(case_id: str):
    try:
        return _store().case(case_id)
    except KeyError:
        raise HTTPException(404, f"沒有這個審查案件：{case_id}") from None


def _reg(reg_id: str):
    try:
        return _store().reg(reg_id)
    except KeyError:
        raise HTTPException(404, f"沒有這則法規異動：{reg_id}") from None


def _public_case(case) -> dict:
    return _cc().mask_obj(case.public())


def _locked(case) -> None:
    if case.locked:
        raise api_error(409, "locked", f"{case.case_id} 已核決並鎖定，不能再修改")


def _guard_session(session_id: str):
    """Agent 正在跑這個案件時不能同時改（同 api_credit 的做法）。回傳要釋放的 lock 或 None。"""
    s = _sessions().get(session_id) if session_id else None
    if s is None:
        return None
    if not s.lock.acquire(blocking=False):
        raise HTTPException(409, "Agent 正在處理這個案件，請稍後再試")
    return s.lock


def check_action_role(session, action_id: str, approve: bool = True, user: dict | None = None) -> None:
    """給 main.py 的 POST /api/actions/{action_id} 在 loop.resume 之前呼叫（T-HN-080、鐵律 20）。
    待確認的動作是 submit_opinion／create_notice、要按「確認」、而登入者不是法遵主管或管理員 → 403。取消不擋。"""
    if not approve or session is None:
        return
    action = session.pending_action(action_id)
    if action is None or action.tool not in SIGN_TOOLS:
        return
    role = (user or getattr(session, "actor", None) or {}).get("role", "")
    if role not in COMPLIANCE_SIGN_ROLES:
        what = "簽署法遵審查意見書" if action.tool == "submit_opinion" else "發出法規異動通報單"
        raise api_error(403, "forbidden", f"{what}需要「{role_name('compliance_head')}」角色。")


def _new_session(request: Request, owner_id: str, workflow_id: str):
    ensure_workflow(request, workflow_id)
    s = _sessions().create(owner_id, workflow_id)
    s.actor = getattr(request.state, "user", None)
    return s


def _get_session(request: Request, sid: str, owner_id: str, workflow_id: str):
    s = _sessions().get(sid) if sid else None
    if s is None or s.workflow_id != workflow_id or s.customer_id != owner_id:
        s = _new_session(request, owner_id, workflow_id)
    s.actor = getattr(request.state, "user", None)
    return s


def _stream(session, message: str, before=None):
    from . import main
    from .agent import loop

    def events():
        if before is not None:
            before()
        yield from loop.run_turn(main.store, session, message)
    return main._stream(session, events)


# ================================================================ C1 文件審查
@router.get("/reviews", dependencies=CP)
def reviews() -> list[dict]:
    return [_public_case(c) for c in _store().cases()]


class CreateIn(BaseModel):
    title: str
    submitter_dept: str
    purpose: str = "其他"
    doc_type: str | None = None
    file_id: str | None = None
    text: str | None = None
    source_workflow: str = "manual"


@router.post("/reviews")
def create_review(body: CreateIn, request: Request) -> dict:
    """送審（登入就可以；F-122 其他流程也走這裡）。PDF 有文字層先抽成 v1；圖片與掃描檔在 AI 初審時看圖。"""
    from .bank.store import BankError
    from .compliance import extract, products
    from .compliance.types import DOC_TYPES
    cc = _cc()
    title = body.title.strip()
    if not title:
        raise HTTPException(400, "請填文件名稱")
    if not (body.text and body.text.strip()) and not body.file_id:
        raise HTTPException(400, "請上傳檔案（file_id）或貼上文字（text）")
    pages, kind = None, "text"
    if body.text and body.text.strip():
        pages = extract.split_text(body.text)
    elif body.file_id:
        from .cloud.uploads import UploadError, get_upload
        try:
            meta = get_upload(body.file_id)
        except UploadError as exc:
            raise HTTPException(404, str(exc)) from exc
        kind = meta["kind"]
        if meta["kind"] == "pdf":
            try:
                got = extract.extract_pdf(meta["path"])
                pages = got if any(p.strip() for p in got) else None
            except Exception:  # 壞檔：留到 AI 初審時看圖
                pages = None
        elif meta["kind"] != "image":
            raise HTTPException(400, "只能送審 PDF、圖片（png／jpg）或貼上文字")
    doc_type, by = body.doc_type, "manual"
    if doc_type not in DOC_TYPES:
        res = products.classify_document(pages or [""], cc.shelf()) if pages else {}
        doc_type, by = res.get("doc_type") or "other", "rule"
    try:
        case = _store().create_case(title, doc_type, body.submitter_dept.strip() or "未填", body.purpose.strip() or "其他",
                                    pages=pages, text=None, file_id=body.file_id, source_workflow=body.source_workflow,
                                    file_kind=kind, doc_type_by=by)
    except BankError as exc:
        raise HTTPException(400, str(exc)) from exc
    from .wealth import audit
    name, uid = request_actor(request, OFFICER)
    audit.append(name, "submit_review", case.case_id, {"title": cc.mask(title), "dept": case.submitter_dept}, actor_id=uid)
    return _public_case(case)


@router.get("/reviews/{case_id}", dependencies=CP)
def review(case_id: str) -> dict:
    return _public_case(_case(case_id))


@router.get("/reviews/{case_id}/file", dependencies=CP)
def review_file(case_id: str):
    """範例案件的原檔（PDF／PNG），給前端 pdf.js 或圖片預覽；上傳的檔案前端改抓 /api/uploads/{file_id}。"""
    from fastapi.responses import FileResponse
    from .tools.extract_text import sample_path
    case = _case(case_id)
    if not case.file:
        raise HTTPException(404, "這個案件是貼上的文字，沒有原檔")
    if case.file.startswith("up_"):
        from .cloud.uploads import UploadError, get_upload
        try:
            meta = get_upload(case.file)
        except UploadError as exc:
            raise HTTPException(404, str(exc)) from exc
        return FileResponse(meta["path"], media_type=meta.get("content_type") or None, filename=meta["filename"])
    path = sample_path(case.file)
    if path is None:
        raise HTTPException(404, f"找不到範例檔：{case.file}")
    media = {".pdf": "application/pdf", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg"}.get(path.suffix.lower())
    return FileResponse(path, media_type=media, filename=path.name)


@router.get("/reviews/{case_id}/audit", dependencies=CP)
def review_audit(case_id: str) -> list[dict]:
    from .wealth import audit
    _case(case_id)
    return audit.entries(case_id)


@router.post("/reviews/{case_id}/run", dependencies=CP)
def run_review(case_id: str, request: Request):
    """按「AI 初審」：建 session（流程 C1）、串流跑一輪。重跑會清掉這一版的 AI 發現與未驗證意見（規則結果由工具重算）。"""
    case = _case(case_id)
    _locked(case)
    session = _new_session(request, case_id, "compliance_review")
    case.session_id = session.session_id
    cc = _cc()

    def before():
        cc.reset_state(session)
        case.findings = [f for f in case.findings if f.source != "ai"]
        for f in case.findings:
            if f.source == "rule+ai":
                f.source = "rule"
        case.unverified = []

    return _stream(session, f"請初審 {case_id}", before)


class DecideIn(BaseModel):
    decision: str
    text: str | None = None
    reason: str | None = None


@router.patch("/reviews/{case_id}/findings/{finding_id}", dependencies=CP)
def decide_finding(case_id: str, finding_id: str, body: DecideIn, request: Request) -> dict:
    """採納／自己改／不採納（必填理由）／改回未處理。寫稽核；重算建議結論。"""
    from .compliance.opinion import recheck_suggestion
    from .wealth import audit
    cc = _cc()
    case = _case(case_id)
    _locked(case)
    f = next((x for x in case.findings if x.finding_id == finding_id), None)
    if f is None:
        raise HTTPException(404, f"沒有這個發現事項：{finding_id}")
    if body.decision not in ("accept", "edit", "reject", "pending"):
        raise HTTPException(400, "decision 只能是 accept、edit、reject 或 pending")
    reason, text = (body.reason or "").strip(), (body.text or "").strip()
    if body.decision == "reject" and not reason:
        raise api_error(400, "reason_required", "不採納一定要寫理由")
    if body.decision == "edit" and not text:
        raise HTTPException(400, "自己改要填改後的文字")
    lock = _guard_session(case.session_id)
    try:
        if body.decision == "edit":
            res = recheck_suggestion(case, f, text)
            f.decision_text, f.recheck = cc.mask(text), {"status": res.get("status"), "rules": list(res.get("rules") or [])}
        if body.decision == "accept" and not f.suggestion:
            raise HTTPException(400, "這一條還沒有建議改法；請用「自己改」或「不採納」")
        f.decision = body.decision
        f.reason = cc.mask(reason) if body.decision == "reject" else ""
        if body.decision != "edit":
            f.decision_text = ""
        cc.update_suggested(case)
        name, uid = request_actor(request, OFFICER)
        if not case.opinion.reviewer:
            case.opinion.reviewer = name
        audit.append(name, "decide_finding", case_id, cc.mask_obj({"finding_id": finding_id, "decision": body.decision,
                                                                     "reason": f.reason}), actor_id=uid)
        return _public_case(case)
    finally:
        if lock is not None:
            lock.release()


@router.post("/reviews/{case_id}/revise", dependencies=CP)
def revise(case_id: str, request: Request) -> dict:
    """產生修訂稿：把採納／自己改的套進文字 → 新版本（純文字，原 PDF 不改）→ 自動重跑全部檢查。"""
    from .compliance.opinion import apply_revisions
    from .wealth import audit
    cc = _cc()
    case = _case(case_id)
    _locked(case)
    v = case.current()
    if v is None:
        raise HTTPException(400, "還沒有版本：先按「AI 初審」")
    chosen = [f for f in case.findings if f.decision in ("accept", "edit")]
    if not chosen:
        raise HTTPException(400, "沒有採納或自己改的項目，不需要產生修訂稿")
    lock = _guard_session(case.session_id)
    try:
        pages = apply_revisions(v.pages, case.findings)
        nv = _store().add_version(case_id, pages, "revise", note=f"套用 {len(chosen)} 條：" + "、".join(f.finding_id for f in chosen))
        result = cc.rerun_checks(case)
        if case.status in ("pending",):
            case.status = "ai_done"
        name, uid = request_actor(request, OFFICER)
        audit.append(name, "revise", case_id, {"version": nv.no, "applied": [f.finding_id for f in chosen], **result}, actor_id=uid)
        return _public_case(case)
    finally:
        if lock is not None:
            lock.release()


@router.get("/reviews/{case_id}/diff", dependencies=CP)
def diff(case_id: str, request: Request) -> dict:
    from .compliance.opinion import diff_versions
    case = _case(case_id)
    q = request.query_params
    try:
        a_no, b_no = int(q.get("from", "1")), int(q.get("to", str(case.current().no if case.current() else 1)))
    except ValueError:
        raise HTTPException(400, "from、to 要是版本號碼") from None
    vs = {v.no: v for v in case.versions}
    if a_no not in vs or b_no not in vs:
        raise HTTPException(404, f"沒有這個版本（有 {sorted(vs)}）")
    return _cc().mask_obj({"from": a_no, "to": b_no, "pages": diff_versions(vs[a_no].pages, vs[b_no].pages)})


class SubmitIn(BaseModel):
    conclusion: str
    comment: str = ""


@router.post("/reviews/{case_id}/submit", dependencies=CP)
def submit(case_id: str, body: SubmitIn, request: Request):
    """選結論、寫意見後「送主管核決」：存進意見書，再跑一輪讓 Agent 呼叫 submit_opinion 跳確認卡（法遵主管按確認）。"""
    from .compliance.types import CONCLUSION_LABEL, CONCLUSIONS
    cc = _cc()
    case = _case(case_id)
    _locked(case)
    if body.conclusion not in CONCLUSIONS:
        raise HTTPException(400, f"conclusion 只能是 {list(CONCLUSIONS)}")
    if case.opinion.suggested is None:
        raise HTTPException(400, "還沒做 AI 初審（沒有建議結論）")
    comment = body.comment.strip()
    if body.conclusion != case.opinion.suggested and not comment:
        raise api_error(400, "comment_required", "選的結論跟建議結論不同，一定要寫理由")
    session = _get_session(request, case.session_id, case_id, "compliance_review")
    case.session_id = session.session_id
    name, _ = request_actor(request, OFFICER)

    def before():
        case.opinion.chosen, case.opinion.comment = body.conclusion, cc.mask(comment)
        case.opinion.reviewer = case.opinion.reviewer or name
        if case.status in ("pending", "ai_done"):
            case.status = "awaiting_sign"

    return _stream(session, f"請把 {case_id} 送主管核決（法遵人員選的結論：{CONCLUSION_LABEL[body.conclusion]}）", before)


# ================================================================ C2 法規異動
@router.get("/reg-updates", dependencies=CP)
def reg_updates() -> list[dict]:
    return [r.public() for r in _store().reg_updates()]


@router.get("/reg-updates/{reg_id}", dependencies=CP)
def reg_update(reg_id: str) -> dict:
    return _reg(reg_id).public()


class RegIn(BaseModel):
    source: str
    title: str
    full_text: str | None = None
    file_id: str | None = None
    date: str | None = None
    url: str = ""


@router.post("/reg-updates", dependencies=CP)
def add_reg(body: RegIn, request: Request) -> dict:
    from .bank.store import BankError
    text = (body.full_text or "").strip()
    if not text and body.file_id:
        from .tools.extract_text import pages_from_upload
        try:
            pages, _ = pages_from_upload(body.file_id)
        except BankError as exc:
            raise HTTPException(400, str(exc)) from exc
        text = "\n".join(pages).strip()
    if not body.title.strip() or not text:
        raise HTTPException(400, "請填標題，並上傳法規 PDF 或貼上全文")
    reg = _store().add_reg(body.source.strip() or "其他", body.title.strip(), text, body.date, body.url)
    from .wealth import audit
    name, uid = request_actor(request, OFFICER)
    audit.append(name, "add_reg", reg.reg_id, {"title": body.title.strip(), "source": reg.source}, actor_id=uid)
    return reg.public()


@router.post("/reg-updates/{reg_id}/run", dependencies=CP)
def run_reg(reg_id: str, request: Request):
    reg = _reg(reg_id)
    if reg.status == "noticed":
        raise api_error(409, "locked", f"{reg_id} 已發出通報單")
    session = _new_session(request, reg_id, "reg_change")
    reg.session_id = session.session_id
    cc = _cc()
    return _stream(session, f"請分析 {reg_id} 的衝擊", lambda: cc.reset_state(session))


class ObligationIn(BaseModel):
    coverage: str | None = None
    owner_dept: str | None = None
    amendment: dict[str, str] | None = None


@router.patch("/reg-updates/{reg_id}/obligations/{ob_id}", dependencies=CP)
def patch_obligation(reg_id: str, ob_id: str, body: ObligationIn, request: Request) -> dict:
    from .compliance.types import COVERAGE
    from .tools.assess_coverage import impact_of
    from .wealth import audit
    cc = _cc()
    reg = _reg(reg_id)
    if reg.status == "noticed":
        raise api_error(409, "locked", f"{reg_id} 已發出通報單，不能再改")
    ob = next((o for o in reg.obligations if o.ob_id == ob_id), None)
    if ob is None:
        raise HTTPException(404, f"沒有這條義務：{ob_id}")
    changed: dict[str, Any] = {}
    if body.coverage is not None:
        if body.coverage not in COVERAGE:
            raise HTTPException(400, f"coverage 只能是 {list(COVERAGE)}")
        ob.coverage = changed["coverage"] = body.coverage
    if body.owner_dept is not None:
        depts = _store().departments or []
        if depts and body.owner_dept not in depts:
            raise HTTPException(400, f"負責單位要在單位清單裡：{depts}")
        ob.owner_dept = changed["owner_dept"] = body.owner_dept
    if body.amendment is not None:
        ob.amendment = cc.mask_obj({k: str(v) for k, v in body.amendment.items() if k in ("original", "proposed", "added")})
        changed["amendment"] = True
    if not changed:
        raise HTTPException(400, "沒有要改的欄位")
    ob.edited_by_human = True
    reg.impact = impact_of(reg)
    name, uid = request_actor(request, OFFICER)
    audit.append(name, "edit_obligation", reg_id, {"ob_id": ob_id, **{k: v for k, v in changed.items() if k != "amendment"}},
                 actor_id=uid)
    return reg.public()


@router.post("/reg-updates/{reg_id}/notice", dependencies=CP)
def notice(reg_id: str, request: Request):
    """按「產生通報單」：跑一輪讓 Agent 呼叫 create_notice 跳確認卡（法遵主管按確認後才有待辦）。"""
    reg = _reg(reg_id)
    if reg.status == "noticed":
        raise api_error(409, "locked", f"{reg_id} 已發出通報單")
    if not reg.obligations or any(o.coverage is None for o in reg.obligations):
        raise HTTPException(400, "還沒完成衝擊分析，請先按「分析衝擊」")
    session = _get_session(request, reg.session_id, reg_id, "reg_change")
    reg.session_id = session.session_id
    name, _ = request_actor(request, OFFICER)
    session.cp_officer = name
    return _stream(session, f"請產生 {reg_id} 的法規異動通報單")


@router.get("/notices")
def notices(request: Request) -> list[dict]:
    """通報單與各單位待辦（登入就可以看；鐵律 17 只擋未登入）。"""
    return [n.public() for n in _store().notices]


def reset() -> None:
    """給 main.py 的 /api/reset 呼叫：法遵資料回到 data/compliance/ 的初始狀態。"""
    _store().reset()
