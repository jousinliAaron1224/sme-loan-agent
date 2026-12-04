"""流程 A 的 API（F-50、F-63～F-66、F-70，README 13.6.1）。

案件清單與明細、授信報告、RM 改段落、AI 審查員題目與 RM 回覆、審查部決定（P1）。
RM 回覆審查員問題只能走這裡（鐵律 14：撰寫 Agent 的 answer_review_question 一律被拒），回覆後寫稽核紀錄並自動重跑合規檢查。
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from .auth.deps import request_actor, require_roles
from .auth.roles import CREDIT_DECISION_ROLES

router = APIRouter(prefix="/api/credit")
REVIEW_DEPT = "審查部 林襄理（虛構）"


def _sessions():
    from .main import sessions
    return sessions


def _store():
    from .credit.store import get_credit_store
    return get_credit_store()


def _report_session(report_id: str):
    session = _sessions().find_proposal(report_id)
    if session is None or getattr(session.proposal, "kind", "") != "credit":
        raise HTTPException(404, f"沒有這份授信報告：{report_id}")
    return session


def _recheck(session, trigger: str) -> dict | None:
    """RM 在畫面改段落或回覆審查員後自動重檢；trigger 標在這一輪（畫面上看得出這一輪為什麼跑）。"""
    from .tools.check_credit_compliance import run_credit_check
    r = session.proposal
    if "propose_terms" not in r.results or r.locked:
        return None
    result = run_credit_check(r, _store(), r.effective_case())
    result["trigger"] = trigger
    return result


@router.get("/cases")
def cases(request: Request) -> list[dict]:
    from .credit.crossval import cross_validate
    store = _store()
    reports = {getattr(p, "case_id", None): p for p in _sessions().proposals() if getattr(p, "kind", "") == "credit"}
    rows = []
    user = getattr(request.state, "user", None) or {}
    for c in store.cases():
        if user.get("role") == "rm" and c.get("rm_id") != user.get("user_id"):
            continue  # F-85：RM 只看 rm_id 是自己的案件
        b = store.borrower(c["customer_id"])
        try:
            cv = cross_validate(store, c["case_id"])
            flags = cv.get("high_count", 0) + cv.get("medium_count", 0)
        except Exception:
            flags = None
        r = reports.get(c["case_id"])
        rows.append({"case_id": c["case_id"], "customer_id": c["customer_id"], "borrower_name": b.get("name"),
                     "requested_amount": c["requested_amount"], "facility_type": c.get("facility_type"),
                     "purpose_text": c.get("purpose_text"), "secured": c.get("secured"),
                     "status": r.status if r else c.get("status", "draft"),
                     "status_label": r.public()["status_label"] if r else "待撰寫", "flag_count": flags,
                     "interested_party": bool(b.get("bank_interested_party"))})
    return rows


@router.get("/cases/{case_id}")
def case_detail(case_id: str) -> dict:
    from .credit.masking import mask_obj
    from .credit.store import CreditError
    store = _store()
    try:
        c = store.case(case_id)
    except CreditError as exc:
        raise HTTPException(404, str(exc))
    from .credit.financials import analyze_financials
    from .credit.relationship import analyze_bank_relationship
    return mask_obj({"case": c, "borrower": store.borrower(c["customer_id"]),
                     "financials": analyze_financials(store, case_id), "relationship": analyze_bank_relationship(store, case_id)})


@router.get("/reports/{report_id}")
def get_report(report_id: str) -> dict:
    r = _report_session(report_id).proposal
    r.refresh_generated()
    return r.public()


class SectionIn(BaseModel):
    text: str
    addresses: list[str] | None = None


@router.patch("/reports/{report_id}/sections/{section_id}")
def patch_section(report_id: str, section_id: str, body: SectionIn, request: Request) -> dict:
    """RM 直接改報告文字 → 段落檢查 → 自動重跑合規檢查（同流程 B 的 F-26）。"""
    from .credit.report import WRITABLE
    from .tools.write_section import apply_text
    from .wealth import audit
    session = _report_session(report_id)
    r = session.proposal
    if section_id not in WRITABLE:
        raise HTTPException(400, f"這一段不能改：{section_id}")
    if r.locked:
        raise HTTPException(409, "授信報告已送審，已鎖定")
    if not session.lock.acquire(blocking=False):
        raise HTTPException(409, "Agent 正在處理這份報告，請稍後再改")
    try:
        section = r.sections[section_id]
        saved = apply_text(r, _store(), section_id, body.text,
                           body.addresses if body.addresses is not None else section.addresses, "rm")
        check = _recheck(session, "RM 改段落")
        name, uid = request_actor(request, r.rm_name)
        audit.append(name, "edit_section", r.report_id, {"section_id": section_id,
                                                         "check_round": (check or {}).get("round")}, actor_id=uid)
        r.refresh_generated()
        return {"section": saved, "compliance": check, "proposal": r.public()}
    finally:
        session.lock.release()


@router.get("/reports/{report_id}/review")
def review_questions(report_id: str) -> list[dict]:
    return _report_session(report_id).proposal.review_questions


class AnswerIn(BaseModel):
    answer: str


@router.post("/reports/{report_id}/review/{question_id}/answer")
def answer_question(report_id: str, question_id: str, body: AnswerIn, request: Request) -> dict:
    """RM 回覆一題（只有這條路能回覆，鐵律 14）→ 寫進第 14 段與稽核紀錄 → 重跑合規檢查（R-C12）。"""
    from .wealth import audit
    session = _report_session(report_id)
    r = session.proposal
    answer = body.answer.strip()
    if not answer:
        raise HTTPException(400, "回覆不能是空的")
    if r.locked:
        raise HTTPException(409, "授信報告已送審，已鎖定")
    q = next((x for x in r.review_questions if x["question_id"] == question_id), None)
    if q is None:
        raise HTTPException(404, f"沒有這一題：{question_id}")
    if not session.lock.acquire(blocking=False):
        raise HTTPException(409, "Agent 正在處理這份報告，請稍後再回覆")
    try:
        name, uid = request_actor(request, r.rm_name)
        q["answer"], q["answered_at"], q["answered_by"] = answer, audit.now_text(), name
        audit.append(name, "answer_review", r.report_id, {"question_id": question_id, "severity": q["severity"]}, actor_id=uid)
        check = _recheck(session, "RM 回覆審查員")
        r.refresh_generated()
        return {"question": q, "compliance": check, "proposal": r.public()}
    finally:
        session.lock.release()


class DecisionIn(BaseModel):
    decision: str            # approve／conditional／return
    comment: str = ""
    conditions: list[str] = []


@router.get("/queue")
def queue() -> list[dict]:
    """F-70（P1）審查部待審清單：已送審的授信報告，待審排前面。"""
    rows = []
    for r in _sessions().proposals():
        if getattr(r, "kind", "") != "credit" or r.status == "draft":
            continue
        terms, score, check = r.results.get("propose_terms") or {}, r.results.get("score_credit") or {}, r.latest_check or {}
        rows.append({"report_id": r.report_id, "proposal_id": r.report_id, "case_id": r.case_id, "borrower_name": r.borrower_name,
                     "rm_name": r.rm_name, "status": r.status, "status_label": r.public()["status_label"],
                     "submitted_at": r.review.get("submitted_at", ""), "amount": terms.get("amount"),
                     "rating": score.get("rating"), "approval_level": terms.get("approval_level"),
                     "block_count": check.get("block_count"), "warn_count": check.get("warn_count")})
    return sorted(rows, key=lambda x: (x["status"] != "pending_review", x["submitted_at"]))


@router.post("/reports/{report_id}/decision", dependencies=[Depends(require_roles(*CREDIT_DECISION_ROLES))])
def decision(report_id: str, body: DecisionIn, request: Request) -> dict:
    """F-70（P1）審查部核准、附條件核准（必填條件）、退件（必填意見）；寫進只增不改的稽核紀錄。AI 不能走這裡（鐵律 13）。"""
    from .wealth import audit
    session = _report_session(report_id)
    r = session.proposal
    if body.decision not in ("approve", "conditional", "return"):
        raise HTTPException(400, "decision 只能是 approve、conditional 或 return")
    comment = body.comment.strip()
    conditions = [c.strip() for c in body.conditions if c.strip()]
    if body.decision == "return" and not comment:
        raise HTTPException(400, "退件一定要寫意見")
    if body.decision == "conditional" and not conditions:
        raise HTTPException(400, "附條件核准一定要寫條件")
    if r.status != "pending_review":
        raise HTTPException(409, f"這份報告目前是「{r.public()['status_label']}」，不是待審查")
    if not session.lock.acquire(blocking=False):
        raise HTTPException(409, "這份報告正在處理中，請稍後再試")
    try:
        name, uid = request_actor(request, REVIEW_DEPT)
        d = {"decision": {"approve": "approved", "conditional": "conditional", "return": "returned"}[body.decision],
             "comment": comment, "conditions": conditions, "reviewer": name, "reviewed_at": audit.now_text()}
        r.status = d["decision"]
        r.review = {**r.review, **d}
        r.review_history.append(dict(d))
        audit.append(name, body.decision, r.report_id, {"comment": comment, "conditions": conditions}, actor_id=uid)
        r.refresh_generated()
        return {"proposal": r.public(), "audit": audit.entries(r.report_id)}
    finally:
        session.lock.release()


@router.get("/reports/{report_id}/audit")
def report_audit(report_id: str) -> list[dict]:
    from .wealth import audit
    _report_session(report_id)
    return audit.entries(report_id)
