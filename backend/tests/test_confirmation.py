"""T-HN-003 確認卡攔截：需要確認的工具在使用者確認前不會改到任何資料。"""
import copy

from app.main import store
from conftest import events_of, new_session


def snapshot():
    return copy.deepcopy(store.accounts), len(store.transactions)


def test_T_HN_003_transfer_waits_for_confirmation_then_cancel(client, no_network):
    sid = new_session(client)
    before = snapshot()
    events = events_of(client.post("/api/chat", json={"session_id": sid, "message": "幫我轉 5000 給媽媽"}))
    confirm = [e for e in events if e["type"] == "confirmation_required"]
    assert len(confirm) == 1 and confirm[0]["tool"] == "transfer_funds"
    assert events[-1]["status"] == "awaiting_confirmation"
    assert not any(e["type"] == "tool_result" and e["tool"] == "transfer_funds" for e in events)
    assert snapshot() == before, "確認前資料不能變"

    events = events_of(client.post(f"/api/actions/{confirm[0]['action_id']}", json={"session_id": sid, "approve": False}))
    assert snapshot() == before, "取消後資料也不能變"
    assert events[-1]["status"] == "completed"
    assert "取消" in [e for e in events if e["type"] == "message"][-1]["text"], "取消後 Agent 要接著回覆"


def test_T_HN_003_transfer_executes_only_after_approve(client, no_network):
    sid = new_session(client)
    balance = store.get_account("P001", None)["balance"]
    events = events_of(client.post("/api/chat", json={"session_id": sid, "message": "幫我轉 3000 給房東"}))
    action_id = next(e["action_id"] for e in events if e["type"] == "confirmation_required")
    assert store.get_account("P001", None)["balance"] == balance

    events = events_of(client.post(f"/api/actions/{action_id}", json={"session_id": sid, "approve": True}))
    assert store.get_account("P001", None)["balance"] == balance - 3000
    assert events[-1]["status"] == "completed"
    # 同一個動作不能確認兩次
    again = events_of(client.post(f"/api/actions/{action_id}", json={"session_id": sid, "approve": True}))
    assert again[-1]["status"] == "error"
    assert store.get_account("P001", None)["balance"] == balance - 3000


def test_T_HN_003_new_question_cancels_pending_action(client, no_network):
    sid = new_session(client)
    before = snapshot()
    events_of(client.post("/api/chat", json={"session_id": sid, "message": "幫我轉 5000 給媽媽"}))
    events = events_of(client.post("/api/chat", json={"session_id": sid, "message": "我的帳戶還有多少錢？"}))
    assert events[-1]["status"] == "completed"
    assert snapshot() == before


def test_T_HN_003_all_money_tools_require_confirmation():
    from app.tools.registry import load_tools
    assert load_tools()["transfer_funds"].requires_confirmation is True
