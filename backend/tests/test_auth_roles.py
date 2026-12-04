"""T-HN-065 角色權限在後端（F-85，鐵律 17）：建 session 的流程、主管覆核、審查部決定都由後端檢查；
順手：理專只看自己的客戶、RM 只看自己的案件。"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.main import app, sessions
from conftest import events_of, login_as


@pytest.fixture()
def as_user(fresh_accounts):
    """as_user("A001") → 用那個帳號登入的 client（同一個測試可以開好幾個）。"""
    opened = []

    def make(user_id: str) -> TestClient:
        c = TestClient(app)
        c.__enter__()
        opened.append(c)
        login_as(c, user_id)
        return c
    yield make
    for c in opened:
        c.__exit__(None, None, None)


def session_status(c, customer_id: str, workflow_id: str | None) -> int:
    body = {"customer_id": customer_id, **({"workflow_id": workflow_id} if workflow_id else {})}
    return c.post("/api/sessions", json=body).status_code


def test_T_HN_065_session_workflow_by_role(as_user):
    advisor, sup, rm, reviewer = as_user("A001"), as_user("S001"), as_user("RM01"), as_user("CR01")
    r = advisor.post("/api/sessions", json={"customer_id": "CR-001", "workflow_id": "credit_memo"})
    assert r.status_code == 403
    assert r.json()["detail"] == {"detail": "這個功能需要「企金 RM」或「審查部」角色。", "code": "forbidden"}
    r = rm.post("/api/sessions", json={"customer_id": "W001", "workflow_id": "wealth_proposal"})
    assert r.status_code == 403 and r.json()["detail"]["detail"] == "這個功能需要「理專」或「財管主管」角色。"
    for c in (advisor, sup, rm, reviewer):   # 沒給 workflow_id = 流程 R（只有管理員）
        r = c.post("/api/sessions", json={"customer_id": "P001"})
        assert r.status_code == 403 and r.json()["detail"]["code"] == "forbidden"
    assert session_status(advisor, "W001", "wealth_proposal") == 200
    assert session_status(sup, "W001", "wealth_proposal") == 200
    assert session_status(rm, "CR-001", "credit_memo") == 200
    assert session_status(reviewer, "CR-001", "credit_memo") == 200
    assert session_status(sup, "CR-001", "credit_memo") == 403
    assert session_status(reviewer, "W001", "wealth_proposal") == 403


def test_T_HN_065_admin_can_use_every_workflow(client):
    assert session_status(client, "P001", None) == 200
    assert session_status(client, "W001", "wealth_proposal") == 200
    assert session_status(client, "CR-001", "credit_memo") == 200


def test_T_HN_065_review_and_decision_roles(as_user):
    advisor, sup, rm, reviewer = as_user("A001"), as_user("S001"), as_user("RM01"), as_user("CR01")
    msg_sup = {"detail": "這個功能需要「財管主管」角色。", "code": "forbidden"}
    msg_cr = {"detail": "這個功能需要「審查部」角色。", "code": "forbidden"}
    for c in (advisor, rm, reviewer):
        r = c.post("/api/proposals/P-x/review", json={"decision": "approve"})
        assert r.status_code == 403 and r.json()["detail"] == msg_sup
        assert c.get("/api/review/queue").status_code == 403
    for c in (advisor, sup, rm):
        r = c.post("/api/credit/reports/CM-x/decision", json={"decision": "approve"})
        assert r.status_code == 403 and r.json()["detail"] == msg_cr
    # 有權限的角色通過檢查（沒有這份文件 → 404，不是 403）
    assert sup.get("/api/review/queue").status_code == 200
    assert sup.post("/api/proposals/P-x/review", json={"decision": "approve"}).status_code == 404
    assert reviewer.post("/api/credit/reports/CM-x/decision", json={"decision": "approve"}).status_code == 404


def test_T_HN_065_supervisor_and_reviewer_decide(as_user, no_network):
    """端到端：理專送出 → 財管主管核准；RM 送審 → 審查部附條件核准（各自的帳號）。"""
    from test_credit_flow import answer_all_high, chat as credit_chat, cr001_drafted
    from test_wealth_e2e import chat, wang_draft

    from app.llm.gateway import reset_gateway
    from app.main import store
    reset_gateway()
    store.reload()
    sessions.clear()
    advisor, sup, rm, reviewer, admin = as_user("A001"), as_user("S001"), as_user("RM01"), as_user("CR01"), as_user("ADM01")
    sid, _ = wang_draft(advisor)
    action_id = next(e["action_id"] for e in chat(advisor, sid, "送出覆核") if e["type"] == "confirmation_required")
    events_of(advisor.post(f"/api/actions/{action_id}", json={"session_id": sid, "approve": True}))
    pid = sup.get("/api/review/queue").json()[0]["proposal_id"]
    assert advisor.post(f"/api/proposals/{pid}/review", json={"decision": "approve"}).status_code == 403
    r = sup.post(f"/api/proposals/{pid}/review", json={"decision": "approve"})
    assert r.status_code == 200 and r.json()["proposal"]["status"] == "approved"

    sid, _ = cr001_drafted(rm)
    answer_all_high(rm, sid)
    events = credit_chat(rm, sid, "已回覆審查員的問題，請更新報告並送審")
    action_id = next(e["action_id"] for e in events if e["type"] == "confirmation_required")
    events_of(rm.post(f"/api/actions/{action_id}", json={"session_id": sid, "approve": True}))
    rid = sessions.get(sid).proposal.report_id
    url = f"/api/credit/reports/{rid}/decision"
    assert rm.post(url, json={"decision": "approve"}).status_code == 403
    r = reviewer.post(url, json={"decision": "conditional", "conditions": ["每季提供自結財報"]})
    assert r.status_code == 200 and r.json()["proposal"]["status"] == "conditional"
    assert admin.get("/api/credit/queue").status_code == 200
    sessions.clear()


def test_T_HN_065_lists_filtered_by_owner(as_user, monkeypatch):
    from app.credit.store import get_credit_store
    from app.wealth.store import get_wealth_store
    advisor, sup, rm, reviewer = as_user("A001"), as_user("S001"), as_user("RM01"), as_user("CR01")
    all_clients = [c["customer_id"] for c in get_wealth_store().clients()]
    mine = next(a["client_ids"] for a in get_wealth_store().advisors() if a["advisor_id"] == "A001")
    assert [c["customer_id"] for c in advisor.get("/api/wealth/clients").json()] == [c for c in all_clients if c in mine]
    assert [c["customer_id"] for c in sup.get("/api/wealth/clients").json()] == all_clients
    all_cases = [c["case_id"] for c in get_credit_store().cases()]
    assert [c["case_id"] for c in rm.get("/api/credit/cases").json()] == all_cases   # 目前資料全是 RM01
    assert [c["case_id"] for c in reviewer.get("/api/credit/cases").json()] == all_cases
    # 不是自己的就看不到
    ws = get_wealth_store()
    monkeypatch.setattr(ws, "_advisors", [{"advisor_id": "A001", "client_ids": ["W002"]}])
    assert [c["customer_id"] for c in advisor.get("/api/wealth/clients").json()] == ["W002"]
    cs = get_credit_store()
    other = [{**c, "rm_id": "RM99"} if c["case_id"] != all_cases[0] else c for c in cs.cases()]
    monkeypatch.setattr(type(cs), "cases", lambda self: other)
    assert [c["case_id"] for c in rm.get("/api/credit/cases").json()] == [all_cases[0]]
    assert len(reviewer.get("/api/credit/cases").json()) == len(all_cases)


# ---- F-94（P1）：稽核紀錄記上操作的行員（舊欄位不變，只多 actor_id）----
def test_F94_audit_records_logged_in_user(client, no_network):
    from app.main import sessions
    from conftest import events_of, login_as
    login_as(client, "RM01")
    sid = client.post("/api/sessions", json={"customer_id": "CR-001", "workflow_id": "credit_memo"}).json()["session_id"]
    events_of(client.post("/api/chat", json={"session_id": sid, "message": "幫我做這件的授信報告"}))
    r = sessions.get(sid).proposal
    q = next(x for x in r.review_questions if x["severity"] == "high")
    res = client.post(f"/api/credit/reports/{r.report_id}/review/{q['question_id']}/answer", json={"answer": "已補他行存摺（模擬）"})
    assert res.status_code == 200, res.text
    entry = [e for e in client.get(f"/api/credit/reports/{r.report_id}/audit").json() if e["action"] == "answer_review"][-1]
    assert entry["actor_id"] == "RM01" and entry["actor"] == "陳經理（虛構）"
    assert {"at", "actor", "action", "proposal_id", "detail"} <= set(entry)
