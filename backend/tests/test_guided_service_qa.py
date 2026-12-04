"""F-295 客服品質引導式工作頁：T-HN-157／158／160／161 的客服品質部分（變更文件第 10 節）。一律離線（mock）。"""
from __future__ import annotations

import pytest

from conftest import events_of, login_as
from app.guided import engine as gengine
from app.service_qa.store import get_store, reset_store

BASE = "/api/service_qa/guided/today"


@pytest.fixture()
def sq(client):
    gengine.reset_all()
    reset_store()
    login_as(client, "SQ01")
    yield client
    gengine.reset_all()
    reset_store()


def ev(client, event, value=None):
    events = events_of(client.post(f"{BASE}/event", json={"event": event, "value": value or {}}))
    assert events[-1]["type"] == "done"
    state = next(e["state"] for e in events if e["type"] == "state")
    return state, [e["message"] for e in events if e["type"] == "error"], events


def comp(state, cid):
    step = next(s for s in state["steps"] if s["open"])
    return next(c for c in step["components"] if c["id"] == cid)


def handle_all(client, state):
    """逐通處理：有轉法遵的選轉法遵，其餘送輔導。"""
    for _ in range(10):
        c = comp(state, "handle")["data"]
        if all(s["status"] != "current" for s in state["steps"]) or c.get("decision"):
            break
        act = "轉法遵" if "轉法遵" in c["actions"] else "送輔導"
        event = "accept" if act == c["actions"][0] else "reject"
        state, err, _ = ev(client, event, {"component_id": "handle", "key": c["key"], "value": act})
        assert not err
    return state


def test_T_HN_161_service_qa_walkthrough(sq):
    """T-HN-161：6 通走完；分數、送出的輔導卡、轉法遵和舊流程（T-HN-125）一致。"""
    s = sq.get(BASE).json()
    assert s["at"] == "batch" and s["title"].startswith("今日通話品檢")
    s, err, events = ev(sq, "next")
    assert not err and s["at"] == "pending"
    assert any(e["type"] == "progress" for e in events)
    st = get_store()
    assert {c.call_id: c.score for c in st.calls()} == {
        "QA-01": 100, "QA-02": 70, "QA-03": 60, "QA-04": 90, "QA-05": 90, "QA-06": 80}
    assert len(s["steps"][1]["ai_did"]) == 6
    cards = comp(s, "pending")["data"]["items"]
    assert [c["id"] for c in cards] == ["QA-02", "QA-03", "QA-04", "QA-05", "QA-06"]
    s, err, _ = ev(sq, "select", {"component_id": "pending", "value": "QA-03"})
    s, err, _ = ev(sq, "next")
    assert not err and s["at"] == "handle"
    assert comp(s, "handle")["data"]["key"] == "QA-03"
    # 第五份 F-350（T-HN-236）：逐通未處理完「下一步」照樣可按（原 T-HN-157 擋下改成不擋，未處理的帶到最後一步）
    assert next(x for x in s["steps"] if x["open"])["can_next"]
    s = handle_all(sq, s)
    s, err, _ = ev(sq, "next")
    assert not err and s["at"] == "coaching"
    secs = comp(s, "coaching")["data"]["sections"]
    assert [x["key"] for x in secs] == ["QA-02", "QA-04", "QA-05", "QA-06"]
    s, err, _ = ev(sq, "field", {"component_id": "coaching", "field": "QA-06", "value": "下次記得報工號。"})
    s, err, _ = ev(sq, "next")
    assert not err and s["at"] == "daily"
    st = get_store()
    assert [c.call_id for c in st.calls() if c.coaching and c.coaching.status == "sent"] == [
        "QA-02", "QA-04", "QA-05", "QA-06"]
    assert st.call("QA-06").coaching.note == "下次記得報工號。"
    assert st.call("QA-03").escalation is not None
    assert "需回電" in str(comp(s, "daily")["data"]["items"])
    s, err, _ = ev(sq, "submit")
    assert not err and s["stage"] == "submitted"
    assert s["steps"][0]["summary"].startswith("6 通完成")


def test_T_HN_157_service_qa_back_keeps_values_and_stale(sq):
    """T-HN-157：回上一步保留值；改了處理方式 → 輔導卡確認變 stale。"""
    sq.get(BASE)
    ev(sq, "next")
    s, _, _ = ev(sq, "next")
    s = handle_all(sq, s)
    s, _, _ = ev(sq, "next")
    assert s["at"] == "coaching"
    s, _, _ = ev(sq, "back")
    assert s["at"] == "handle" and comp(s, "handle")["data"]["decision"]
    s, _, _ = ev(sq, "next")
    s, _, _ = ev(sq, "next")
    assert s["at"] == "daily"
    s, _, _ = ev(sq, "goto", {"step": "handle"})
    s, _, _ = ev(sq, "reject", {"component_id": "handle", "key": "QA-06", "value": "不處理"})
    assert s["steps"][2]["status"] == "current" and s["steps"][3]["status"] == "stale"


def test_T_HN_158_service_qa_events_do_not_call_model(sq, monkeypatch):
    """T-HN-158：field／select／goto／back 不呼叫模型、不加對話；next 只加一則。"""
    from app.llm.providers import mock_provider
    calls = []
    orig = mock_provider.MockProvider.complete
    monkeypatch.setattr(mock_provider.MockProvider, "complete",
                        lambda self, *a, **k: calls.append(1) or orig(self, *a, **k))
    sq.get(BASE)
    s, _, _ = ev(sq, "next")
    n_calls, n_chat = len(calls), len(s["chat"])
    assert n_calls > 0
    for e, v in (("select", {"component_id": "pending", "value": "QA-04"}), ("goto", {"step": "batch"}),
                 ("goto", {"step": "pending"}), ("select", {"option": "x"})):
        s, _, _ = ev(sq, e, v)
    assert len(calls) == n_calls and len(s["chat"]) == n_chat
    s, _, _ = ev(sq, "next")
    assert len(s["chat"]) == n_chat + 1


def test_T_HN_160_service_qa_agent_text_rules(sq):
    """T-HN-160：每則 Agent 訊息 ≤ 60 字、最多一個問號、選項 0 或 2～4 個；不出現英文工具名。"""
    sq.get(BASE)
    ev(sq, "next")
    s, _, _ = ev(sq, "next")
    s = handle_all(sq, s)
    ev(sq, "next")
    ev(sq, "next")
    s, _, _ = ev(sq, "submit")
    for m in s["chat"]:
        if m["who"] != "agent":
            continue
        assert len(m["text"]) <= 60, m["text"]
        assert m["text"].count("？") + m["text"].count("?") <= 1
        assert len(m["options"]) in (0, 2, 3, 4)
    text = str(s)
    for bad in ("qa_call", "send_coaching", "escalate_to_compliance", "mock", "LLM", "CLOUD_MODE"):
        assert bad not in text


def test_T_HN_157_service_qa_unknown_subject(client):
    login_as(client, "SQ01")
    assert client.get("/api/service_qa/guided/QA-99").status_code == 404
