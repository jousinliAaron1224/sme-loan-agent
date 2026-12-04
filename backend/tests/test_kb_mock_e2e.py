"""T-HN-012 mock 知識問答端到端（財管規定）。"""
from conftest import events_of, new_session, wealth_session


def test_T_HN_012_mock_kb_question_cites_this_turn(client, no_network):
    sid = wealth_session(client)
    events = events_of(client.post("/api/chat", json={"session_id": sid, "message": "高齡客戶可以推介 RR5 商品嗎？"}))
    calls = [e for e in events if e["type"] == "tool_call"]
    assert [c["tool"] for c in calls] == ["search_bank_docs"]
    found = {p["id"] for e in events if e["type"] == "tool_result" for p in (e["result"] or {}).get("passages", [])}
    message = [e for e in events if e["type"] == "message"][-1]
    assert message["citations"], "回覆要有引用"
    for c in message["citations"]:
        assert c["valid"] and c["id"] in found and c["passage"]["text"]
    assert message["citations"][0]["id"].startswith("KB-POL-03-")  # 高齡客戶服務內規
    assert events[-1]["status"] == "completed"


def test_T_HN_012_mock_not_found_says_so(client, no_network):
    sid = wealth_session(client)
    events = events_of(client.post("/api/chat", json={"session_id": sid, "message": "你們有賣黃金存摺嗎？"}))
    message = [e for e in events if e["type"] == "message"][-1]
    assert "沒有這項資訊" in message["text"] and message["citations"] == []


def test_T_HN_012_transfer_still_wins_over_kb(client, no_network):
    sid = new_session(client)
    events = events_of(client.post("/api/chat", json={"session_id": sid, "message": "轉 5000 給媽媽"}))
    assert any(e["type"] == "confirmation_required" for e in events)
    assert not any(e["type"] == "tool_call" and e["tool"] == "search_bank_docs" for e in events)
