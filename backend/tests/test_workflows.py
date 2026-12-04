"""T-HN-016：流程切換不影響現有功能（F-19）。"""
from conftest import events_of


def test_T_HN_016_default_is_retail(client, no_network):
    r = client.post("/api/sessions", json={"customer_id": "P001"}).json()
    assert r["workflow_id"] == "retail_demo"
    events = events_of(client.post("/api/chat", json={"session_id": r["session_id"], "message": "我的帳戶還有多少錢？"}))
    assert any(e["type"] == "tool_call" and e["tool"] == "get_account_balance" for e in events)


def test_T_HN_016_workflows_listed(client):
    ids = [w["workflow_id"] for w in client.get("/api/workflows").json()]
    assert ids[:2] == ["retail_demo", "wealth_proposal"]  # 流程 A（credit_memo）接在後面，T-HN-039


def test_T_HN_016_unknown_workflow_404(client):
    assert client.post("/api/sessions", json={"customer_id": "P001", "workflow_id": "nope"}).status_code == 404


def test_T_HN_016_tools_limited_to_workflow():
    from app.workflows import get_workflow
    from app.tools.registry import tool_specs
    retail = {t.name for t in tool_specs(get_workflow("retail_demo").tools)}
    assert "transfer_funds" in retail and "check_compliance" not in retail
