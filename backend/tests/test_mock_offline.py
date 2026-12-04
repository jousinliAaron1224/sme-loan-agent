"""T-HN-001 mock 離線端到端。"""
from conftest import events_of, new_session


def test_T_HN_001_mock_offline_end_to_end(client, no_network):
    sid = new_session(client)
    events = events_of(client.post("/api/chat", json={"session_id": sid, "message": "我的帳戶還有多少錢？"}))
    types = [e["type"] for e in events]
    assert "tool_call" in types, "Agent 至少要呼叫 1 個工具"
    assert any(e["type"] == "tool_result" and e["ok"] for e in events)
    messages = [e for e in events if e["type"] == "message"]
    assert messages and "NT$" in messages[-1]["text"]
    assert events[-1] == {"type": "done", "status": "completed"}


def test_T_HN_001_multi_step_and_business_customer(client, no_network):
    sid = new_session(client, "B001")
    events = events_of(client.post("/api/chat", json={"session_id": sid, "message": "幫我分析最近三個月的支出"}))
    tools = [e["tool"] for e in events if e["type"] == "tool_call"]
    assert tools == ["get_recent_transactions", "calculate_spending_stats"]
    assert events[-1]["status"] == "completed"
