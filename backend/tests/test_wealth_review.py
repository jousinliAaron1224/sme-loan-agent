"""T-HN-029 主管覆核（F-28）：退回一定要有意見；核准後狀態「已核准」並寫入稽核紀錄；稽核紀錄沒有修改或刪除的函式。"""
import ast
import json
from pathlib import Path

from app.wealth import audit
from conftest import events_of
from test_wealth_e2e import chat, wang_draft


def submitted(client):
    sid, _ = wang_draft(client)
    events = chat(client, sid, "送出覆核")
    action_id = next(e["action_id"] for e in events if e["type"] == "confirmation_required")
    events_of(client.post(f"/api/actions/{action_id}", json={"session_id": sid, "approve": True}))
    pid = client.get("/api/review/queue").json()[0]["proposal_id"]
    return sid, pid


def test_T_HN_029_queue_lists_submitted(client, no_network):
    _, pid = submitted(client)
    rows = client.get("/api/review/queue").json()
    assert rows[0]["proposal_id"] == pid and rows[0]["status"] == "pending_review" and rows[0]["block_count"] == 0


def test_T_HN_029_return_requires_comment(client, no_network):
    _, pid = submitted(client)
    r = client.post(f"/api/proposals/{pid}/review", json={"decision": "return", "comment": "  "})
    assert r.status_code == 400
    r = client.post(f"/api/proposals/{pid}/review", json={"decision": "return", "comment": "第 6 段請補充美元商品的匯率風險"})
    p = r.json()["proposal"]
    assert p["status"] == "returned" and not p["locked"]
    assert p["review"]["comment"].startswith("第 6 段")


def test_T_HN_029_returned_comment_reaches_agent(client, no_network):
    from app.main import sessions
    from app.workflows import get_workflow
    sid, pid = submitted(client)
    client.post(f"/api/proposals/{pid}/review", json={"decision": "return", "comment": "請補充匯率風險"})
    prompt = get_workflow("wealth_proposal").system_prompt(None, sessions.get(sid))
    assert "請補充匯率風險" in prompt


def test_T_HN_029_approve_writes_audit(client, no_network):
    _, pid = submitted(client)
    r = client.post(f"/api/proposals/{pid}/review", json={"decision": "approve"})
    assert r.json()["proposal"]["status"] == "approved" and r.json()["proposal"]["status_label"] == "已核准"
    actions = [e["action"] for e in client.get(f"/api/proposals/{pid}/audit").json()]
    assert actions[-2:] == ["submit", "approve"]
    lines = [json.loads(x) for x in audit.audit_path().read_text(encoding="utf-8").splitlines()]
    assert any(x["proposal_id"] == pid and x["action"] == "approve" for x in lines)
    # 核准後不能再覆核
    assert client.post(f"/api/proposals/{pid}/review", json={"decision": "return", "comment": "x"}).status_code == 409


def test_T_HN_029_audit_has_no_update_or_delete():
    tree = ast.parse(Path(audit.__file__).read_text(encoding="utf-8"))
    names = {n.name for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)}
    assert names == {"audit_path", "now_text", "append", "entries"}
    assert not any(w in n for n in names for w in ("delete", "remove", "update", "clear", "edit", "pop"))
