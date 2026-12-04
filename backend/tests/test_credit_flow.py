"""流程 A 端到端（mock、斷網）：T-HN-039 註冊與切換、T-HN-048 審查員唯讀、T-HN-049 送審關卡、
T-HN-050～052 的 API 部分、T-HN-053～055 三個腳本化案件、T-HN-057 審查部決定（P1）。"""
import json
import re

from app.main import sessions
from conftest import events_of, new_session

REPORT_Q = "幫我做這件的授信報告"


def chat(client, sid: str, message: str) -> list[dict]:
    return events_of(client.post("/api/chat", json={"session_id": sid, "message": message}))


def tools_called(events: list[dict]) -> list[str]:
    return [e["tool"] for e in events if e["type"] == "tool_call"]


def checks(events: list[dict]) -> list[dict]:
    return [e["result"] for e in events if e["type"] == "compliance_result"]


def last_message(events: list[dict]) -> str:
    return [e for e in events if e["type"] == "message"][-1]["text"]


def credit_session(client, case_id: str) -> str:
    return new_session(client, case_id, "credit_memo")


def cr001_drafted(client):
    sid = credit_session(client, "CR-001")
    return sid, chat(client, sid, REPORT_Q)


def answer_all_high(client, sid: str) -> None:
    r = sessions.get(sid).proposal
    for q in r.review_questions:
        if q["severity"] == "high":
            res = client.post(f"/api/credit/reports/{r.report_id}/review/{q['question_id']}/answer",
                              json={"answer": "部分客戶貨款匯入他行帳戶，已補上他行存摺（模擬）"})
            assert res.status_code == 200, res.text


# ---- T-HN-039 ----
def test_T_HN_039_credit_workflow_registered(client):
    wfs = {w["workflow_id"]: w for w in client.get("/api/workflows").json()}
    assert "credit_memo" in wfs and wfs["credit_memo"]["user_role"] == "rm"
    a, b = set(wfs["credit_memo"]["tools"]), set(wfs["wealth_proposal"]["tools"])
    assert "check_credit_compliance" in a and "check_compliance" not in a
    assert "check_credit_compliance" not in b and "submit_credit_case" not in b
    assert client.post("/api/sessions", json={"customer_id": "W001", "workflow_id": "credit_memo"}).status_code == 404
    rows = client.get("/api/credit/cases").json()
    assert [r["case_id"] for r in rows][:3] == ["CR-001", "CR-002", "CR-003"]


def test_T_HN_039_switching_keeps_wealth_session(client, no_network):
    from test_wealth_e2e import wang_draft
    wsid, _ = wang_draft(client)
    sid = credit_session(client, "CR-003")
    chat(client, sid, REPORT_Q)
    p = sessions.get(wsid).proposal
    assert getattr(p, "kind", "") != "credit" and p.latest_check is not None
    assert all(r["proposal_id"] != sessions.get(sid).proposal for r in client.get("/api/review/queue").json())


# ---- T-HN-053 CR-001 ----
def test_T_HN_053_cr001_block_fix_review_submit(client, no_network):
    sid, events = cr001_drafted(client)
    results = checks(events)
    assert results and "R-C08" in results[0]["blocks"], "第一版 500 萬要被 R-C08 擋下"
    assert results[-1]["block_count"] == 0, "修正後不能再有 BLOCK"
    r = sessions.get(sid).proposal
    assert r.results["propose_terms"]["amount"] < 5_000_000
    qs = next(e for e in events if e["type"] == "review_questions")["questions"]
    assert len(qs) >= 3 and any(q["severity"] == "high" for q in qs)
    assert "request_ai_review" in tools_called(events) and "submit_credit_case" not in tools_called(events)
    answer_all_high(client, sid)
    events = chat(client, sid, "已回覆審查員的問題，請更新報告並送審")
    cards = [e for e in events if e["type"] == "confirmation_required"]
    assert cards and cards[0]["card"]["title"] == "送審查部審查"
    assert "主要收款帳戶移入本行" in "；".join(r.results["propose_terms"]["conditions"])


# ---- T-HN-054 CR-002 ----
def test_T_HN_054_cr002_interested_party(client, no_network):
    sid = credit_session(client, "CR-002")
    events = chat(client, sid, REPORT_Q)
    assert "R-C04" in checks(events)[-1]["blocks"]
    assert "update_credit_case" not in tools_called(events), "Agent 不能自行改成擔保"
    assert "選項" in last_message(events)
    events = chat(client, sid, "客戶同意以定存質押")
    assert "update_credit_case" in tools_called(events)
    last = checks(events)[-1]
    assert "R-C04" not in last["blocks"] and "R-C05" in last["warns"] and last["block_count"] == 0


# ---- T-HN-055 CR-003 ----
def test_T_HN_055_cr003_missing_documents_stops(client, no_network):
    sid = credit_session(client, "CR-003")
    events = chat(client, sid, REPORT_Q)
    called = tools_called(events)
    assert "check_documents" in called
    later = {"analyze_financials", "analyze_bank_relationship", "cross_validate", "estimate_credit_need",
             "propose_terms", "write_section", "check_credit_compliance"}
    assert not later & set(called)
    text = last_message(events)
    assert "D05" in text and "D07" in text


# ---- T-HN-048 審查員唯讀 ----
def test_T_HN_048_reviewer_has_no_tools(client, no_network, monkeypatch):
    from app.llm import gateway as gw
    from app.tools.request_ai_review import REVIEWER_TOOLS
    assert REVIEWER_TOOLS == ()
    seen = []
    real = gw.LLMGateway.complete

    def spy(self, system, messages, tools):
        if "【AI 審查員】" in system:
            seen.append(list(tools))
        return real(self, system, messages, tools)
    monkeypatch.setattr(gw.LLMGateway, "complete", spy)
    cr001_drafted(client)
    assert seen and all(t == [] for t in seen), "審查員呼叫閘道時不能帶任何工具"


def test_T_HN_048_agent_cannot_answer(client, no_network):
    from app.bank.store import BankError
    from app.tools.registry import ToolContext, load_tools
    sid, _ = cr001_drafted(client)
    s = sessions.get(sid)
    try:
        load_tools()["answer_review_question"].handler({"question_id": "Q1", "answer": "x"},
                                                       ToolContext(store=None, customer_id="CR-001", session=s))
        raise AssertionError("撰寫 Agent 回覆審查員要被拒")
    except BankError:
        pass
    assert all(not q.get("answer") for q in s.proposal.review_questions)


# ---- T-HN-049 送審關卡 ----
def test_T_HN_049_submit_gate(client, no_network):
    sid, _ = cr001_drafted(client)
    r = sessions.get(sid).proposal
    assert any("high" in x for x in r.submit_problems()), "high 問題沒回覆不能送"
    events = chat(client, sid, "送審")
    assert not any(e["type"] == "confirmation_required" for e in events)
    answer_all_high(client, sid)
    events = chat(client, sid, "已回覆審查員的問題，請更新報告並送審")
    action_id = next(e["action_id"] for e in events if e["type"] == "confirmation_required")
    assert r.status == "draft" and not r.locked, "確認前狀態不變"
    events_of(client.post(f"/api/actions/{action_id}", json={"session_id": sid, "approve": True}))
    assert r.status == "pending_review" and r.locked


# ---- T-HN-050／051 API 部分 ----
def test_T_HN_050_tampered_finding_blocks(client, no_network):
    sid, _ = cr001_drafted(client)
    r = sessions.get(sid).proposal
    f = next(x for x in r.recorded_findings if x["severity"] == "high")
    f["a"]["value"] = (f["a"]["value"] or 0) + 1_000_000   # 改證據數字
    res = client.patch(f"/api/credit/reports/{r.report_id}/sections/c11_risks", json={"text": "主要風險待 RM 查證。"})
    assert "R-C03" in res.json()["compliance"]["blocks"]


def test_T_HN_051_no_credit_decision_text(client, no_network):
    sid, _ = cr001_drafted(client)
    r = sessions.get(sid).proposal
    res = client.patch(f"/api/credit/reports/{r.report_id}/sections/c12_terms", json={"text": "本案已核准，同意貸放。"})
    body = res.json()
    assert "R-C14" in body["compliance"]["blocks"]
    assert r.status == "draft", "只有審查部（人）能改成核准"


# ---- T-HN-052 個資遮罩 ----
def test_T_HN_052_no_unmasked_ids(client, no_network):
    from app.wealth import audit
    sid, events = cr001_drafted(client)
    r = sessions.get(sid).proposal
    blob = json.dumps(r.public(), ensure_ascii=False) + json.dumps(events, ensure_ascii=False)
    if audit.audit_path().exists():
        blob += audit.audit_path().read_text(encoding="utf-8")
    assert not re.search(r"FAKE-(ID|TAX)-[A-Z0-9]{4,}", blob), "報告、事件、稽核紀錄不能有完整的身分證字號或統編"


# ---- T-HN-057 審查部決定（P1） ----
def test_T_HN_057_dept_decision(client, no_network):
    sid, _ = cr001_drafted(client)
    answer_all_high(client, sid)
    events = chat(client, sid, "已回覆審查員的問題，請更新報告並送審")
    action_id = next(e["action_id"] for e in events if e["type"] == "confirmation_required")
    events_of(client.post(f"/api/actions/{action_id}", json={"session_id": sid, "approve": True}))
    rid = sessions.get(sid).proposal.report_id
    assert client.get("/api/credit/queue").json()[0]["report_id"] == rid
    url = f"/api/credit/reports/{rid}/decision"
    assert client.post(url, json={"decision": "return", "comment": " "}).status_code == 400
    assert client.post(url, json={"decision": "conditional", "conditions": []}).status_code == 400
    ok = client.post(url, json={"decision": "conditional", "conditions": ["每季提供自結財報"]})
    assert ok.json()["proposal"]["status"] == "conditional"
    actions = [e["action"] for e in client.get(f"/api/credit/reports/{rid}/audit").json()]
    assert actions[-1] == "conditional" and "submit" in actions and "answer_review" in actions
    assert client.post(url, json={"decision": "approve"}).status_code == 409
