"""授信引導式工作頁（F-291）：變更文件第 10 節 T-HN-155～161 的授信部分。一律 mock、離線。"""
import re

import pytest

from app.credit.guided import FLOW
from app.guided import engine
from app.main import sessions

RM = {"user_id": "RM01", "role": "rm", "name": "陳經理"}


@pytest.fixture()
def g(client, no_network):
    engine.reset_all()
    yield
    engine.reset_all()


def send(case, event, value=None):
    events = list(engine.handle(FLOW, case, RM, event, value))
    assert events[-1] == {"type": "done"}
    errors = [e["message"] for e in events if e["type"] == "error"]
    return events[-2]["state"], errors


def state(case):
    return engine.open_session(FLOW, case, RM).to_state()


def step(s, sid):
    return next(x for x in s["steps"] if x["id"] == sid)


def comp(s, sid, cid):
    return next(c for c in step(s, sid)["components"] if c["id"] == cid)


def report(case):
    return engine.open_session(FLOW, case, RM).ctx["session"].proposal


def answer_all(case, sid, cid):
    s = state(case)
    for q in comp(s, sid, cid)["data"]["items"]:
        if not q.get("answer"):
            s, err = send(case, "answer", {"component_id": cid, "key": q["key"], "value": q["choices"][0]})
            assert not err, err
    return s


def run_to_submit(case):
    for sid in ("documents", "external"):
        s, err = send(case, "next")
        assert not err, (sid, err)
    answer_all(case, "doubts", "doubts")
    s, err = send(case, "next")
    assert not err, err
    s, err = send(case, "next")             # 額度與條件：採用 AI 預選
    assert not err, err
    answer_all(case, "review", "review")
    s, err = send(case, "next")
    assert not err, err
    return s


# ---- T-HN-161 CR-001：建議額度 350 萬、2 項承諾條件、送審 ----
def test_T_HN_161_credit_cr001_mainline(g):
    s = state("CR-001")
    assert s["at"] == "documents" and step(s, "documents")["status"] == "current"
    run_to_submit("CR-001")
    r = report("CR-001")
    terms = r.results["propose_terms"]
    assert terms["amount"] == 3_500_000
    assert "主要收款帳戶移入本行" in terms["conditions"] and "每兩個月提供 401 營業稅申報書" in terms["conditions"]
    assert r.latest_check["block_count"] == 0
    s, err = send("CR-001", "submit")
    assert not err and s["stage"] == "submitted"
    assert r.status == "pending_review" and r.locked
    assert step(s, "terms")["summary"] == "350 萬・1 年・2 項條件"


# ---- T-HN-161 CR-002：利害關係人＋無擔保 → 停止；改為十足擔保後 R-C04 消失、R-C05 WARN ----
def test_T_HN_161_credit_cr002_interested_party(g):
    send("CR-002", "next")
    s = state("CR-002")
    assert step(s, "external")["status"] == "stopped"
    assert "利害關係人" in step(s, "external")["stop_reason"]
    _, err = send("CR-002", "next")
    assert err, "停止的步驟不能往下"
    s, err = send("CR-002", "accept", {"choice": "secured"})
    assert not err and step(s, "external")["status"] == "current" and step(s, "external")["can_next"]
    run_to_submit_from_external("CR-002")
    last = report("CR-002").latest_check
    assert "R-C04" not in last["blocks"] and "R-C05" in last["warns"] and last["block_count"] == 0


def run_to_submit_from_external(case):
    send(case, "next")
    s = state(case)
    if comp_or_none(s, "doubts", "doubts"):
        answer_all(case, "doubts", "doubts")
    for _ in range(2):
        _, err = send(case, "next")
        assert not err, err
    answer_all(case, "review", "review")
    _, err = send(case, "next")
    assert not err, err


def comp_or_none(s, sid, cid):
    return next((c for c in step(s, sid)["components"] if c["id"] == cid), None)


# ---- T-HN-161 CR-003：缺 D05、D07 → 第 1 步停止，可產生補件通知 ----
def test_T_HN_161_credit_cr003_missing_docs(g):
    s = state("CR-003")
    st = step(s, "documents")
    # 第五份 F-348：停止原因寫文件名稱，不寫 D05／D07 代碼
    assert st["status"] == "stopped" and "缺 2 份文件" in st["stop_reason"] and "D05" not in st["stop_reason"]
    _, err = send("CR-003", "next")
    assert err
    s, err = send("CR-003", "select", {"action": "notice"})
    assert not err and comp(s, "documents", "notice")
    assert "外部" not in "".join(m["text"] for m in s["chat"]), "缺件時不能往下做"


# ---- T-HN-157 必填、回上一步保留值、stale ----
def test_T_HN_157_credit_state_machine(g):
    send("CR-001", "next")
    s, _ = send("CR-001", "next")
    # 第五份 F-350（T-HN-259）：疑點沒回覆「下一步」照樣可按，改在最後一步列「還有 N 項沒有處理」
    assert s["at"] == "doubts" and step(s, "doubts")["can_next"] and step(s, "doubts")["bulk"]
    q = comp(s, "doubts", "doubts")["data"]["items"][0]
    send("CR-001", "answer", {"component_id": "doubts", "key": q["key"], "value": "部分貨款匯入他行帳戶"})
    send("CR-001", "back")
    s, _ = send("CR-001", "goto", {"step": "doubts"})
    assert comp(s, "doubts", "doubts")["data"]["items"][0]["answer"] == "部分貨款匯入他行帳戶"
    answer_all("CR-001", "doubts", "doubts")
    send("CR-001", "next")
    send("CR-001", "next")          # 額度與條件確認 → 審查員提問
    s, _ = send("CR-001", "goto", {"step": "terms"})
    s, err = send("CR-001", "field", {"component_id": "amount", "field": "amount", "value": 3_200_000})
    assert not err
    s, _ = send("CR-001", "goto", {"step": "doubts"})
    assert step(s, "terms")["status"] == "stale" or step(s, "review")["status"] == "stale"


# ---- T-HN-158 改值不呼叫模型、不新增對話；next 只新增一則 ----
def test_T_HN_158_credit_no_model_on_field(g, monkeypatch):
    from app.llm import gateway
    calls = []
    real = gateway.LLMGateway.complete if hasattr(gateway, "LLMGateway") else None
    send("CR-001", "next")
    send("CR-001", "next")
    answer_all("CR-001", "doubts", "doubts")
    send("CR-001", "next")
    if real is not None:
        monkeypatch.setattr(gateway.LLMGateway, "complete", lambda *a, **k: calls.append(1) or real(*a, **k))
    n = len(state("CR-001")["chat"])
    send("CR-001", "field", {"component_id": "amount", "field": "amount", "value": 3_000_000})
    send("CR-001", "select", {"component_id": "commitments", "key": "commitments", "value": ["主要收款帳戶移入本行"]})
    send("CR-001", "back")
    send("CR-001", "goto", {"step": "terms"})
    s = state("CR-001")
    assert len(s["chat"]) == n and not calls
    s, err = send("CR-001", "next")
    assert not err and len(s["chat"]) == n + 1 and s["chat"][-1]["who"] == "agent"


# ---- T-HN-160 對話格式：每則 ≤ 60 字、最多一個問號、選項 0 或 2～4 個 ----
def test_T_HN_160_credit_chat_format(g):
    run_to_submit("CR-001")
    send("CR-001", "submit")
    send("CR-002", "next")
    send("CR-002", "accept", {"choice": "secured"})
    run_to_submit_from_external("CR-002")
    state("CR-003")
    send("CR-003", "reject")
    for case in ("CR-001", "CR-002", "CR-003"):
        for m in state(case)["chat"]:
            if m["who"] != "agent":
                continue
            assert len(m["text"]) <= 60, m["text"]
            assert m["text"].count("？") <= 1, m["text"]
            assert len(m["options"]) == 0 or 2 <= len(m["options"]) <= 4, m


# ---- T-HN-155（鐵律 34）畫面狀態沒有工具英文名、JSON、mock ----
def test_T_HN_155_credit_no_code_in_state(g):
    from app.tools.registry import load_tools
    run_to_submit("CR-001")
    blob = str(state("CR-001"))
    for name in load_tools():
        assert name not in blob, name
    assert not re.search(r"\bmock\b|LLM：|CLOUD_MODE", blob)


def test_T_HN_155_credit_api(client):
    from conftest import login_as
    login_as(client, "RM01")
    res = client.get("/api/credit/guided/CR-001")
    assert res.status_code == 200 and res.json()["steps"][0]["id"] == "documents"
    assert client.get("/api/credit/guided/NOPE").status_code == 404
