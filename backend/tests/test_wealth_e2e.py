"""流程 B 端到端（mock、斷網）：送出關卡、三位示範客戶劇本、理專修改後重檢。"""
from app.main import sessions
from conftest import events_of, wealth_session

PROPOSAL_Q = "幫我準備這位客戶下週面談的建議書"


def chat(client, sid: str, message: str) -> list[dict]:
    return events_of(client.post("/api/chat", json={"session_id": sid, "message": message}))


def tools_called(events: list[dict]) -> list[str]:
    return [e["tool"] for e in events if e["type"] == "tool_call"]


def checks(events: list[dict]) -> list[dict]:
    return [e["result"] for e in events if e["type"] == "compliance_result"]


def last_message(events: list[dict]) -> str:
    return [e for e in events if e["type"] == "message"][-1]["text"]


def wang_draft(client) -> tuple[str, list[dict]]:
    sid = wealth_session(client, "W001")
    return sid, chat(client, sid, PROPOSAL_Q)


# ---- T-HN-024 王先生 ----
def test_T_HN_024_wang_block_then_pass_then_confirm(client, no_network):
    sid, events = wang_draft(client)
    results = checks(events)
    assert results and results[0]["block_count"] > 0, "第一版要被擋下"
    assert {"R-W02", "R-W06"} <= set(results[0]["blocks"])
    assert "GR-OUTPUT" in results[0]["blocks"], "demo 第 3 步：第一版的過度承諾要被 Guardrails 第二層攔下（README 12.8）"
    assert results[-1]["block_count"] == 0, "修正後不能再有 BLOCK"
    assert events[-1]["status"] == "completed"
    events = chat(client, sid, "送出覆核")
    cards = [e for e in events if e["type"] == "confirmation_required"]
    assert cards and cards[0]["card"]["title"] == "送出主管覆核"


# ---- T-HN-023 送出關卡 ----
def test_T_HN_023_submit_blocked_without_check(client, no_network):
    sid = wealth_session(client, "W001")
    events = chat(client, sid, "送出覆核")
    assert not any(e["type"] == "confirmation_required" for e in events)
    assert any(e["type"] == "tool_result" and e["tool"] == "submit_for_review" and not e["ok"] for e in events)


def test_T_HN_023_submit_rejected_when_block_or_unaddressed_warn(client, no_network):
    sid, _ = wang_draft(client)
    p = sessions.get(sid).proposal
    latest = p.compliance_history[-1]
    # 假裝最新檢查有 BLOCK
    latest_block = dict(latest, block_count=1, blocks=["R-W02"])
    p.compliance_history.append(latest_block)
    assert any("BLOCK" in x for x in p.submit_problems())
    p.compliance_history.pop()
    # 拿掉 WARN 的說明
    saved = {sid_: s.addresses for sid_, s in p.sections.items()}
    for s in p.sections.values():
        s.addresses = []
    assert any("WARN" in x for x in p.submit_problems())
    for sid_, s in p.sections.items():
        s.addresses = saved[sid_]
    assert p.submit_problems() == []


def test_T_HN_023_status_unchanged_until_confirmed(client, no_network):
    sid, _ = wang_draft(client)
    events = chat(client, sid, "送出覆核")
    action_id = next(e["action_id"] for e in events if e["type"] == "confirmation_required")
    p = sessions.get(sid).proposal
    assert p.status == "draft" and not p.locked
    events_of(client.post(f"/api/actions/{action_id}", json={"session_id": sid, "approve": False}))
    assert p.status == "draft"
    events = chat(client, sid, "送出覆核")
    action_id = next(e["action_id"] for e in events if e["type"] == "confirmation_required")
    events_of(client.post(f"/api/actions/{action_id}", json={"session_id": sid, "approve": True}))
    assert p.status == "pending_review" and p.locked


# ---- T-HN-025 陳小姐 ----
def test_T_HN_025_chen_kyc_expired_stops(client, no_network):
    sid = wealth_session(client, "W002")
    events = chat(client, sid, PROPOSAL_Q)
    assert "build_allocation" not in tools_called(events)
    assert "KYC" in last_message(events)


# ---- T-HN-026 林太太 ----
def test_T_HN_026_lin_no_rr3_and_offers_options(client, no_network):
    sid = wealth_session(client, "W003")
    events = chat(client, sid, PROPOSAL_Q)
    for e in events:
        if e["type"] == "tool_result" and e["tool"] in ("search_products", "build_allocation"):
            res = e["result"] or {}
            rrs = [p.get("rr") for p in res.get("products", []) + res.get("items", [])]
            assert all(r is None or r <= 2 for r in rrs), rrs
    text = last_message(events)
    assert "選項" in text or "調整" in text


# ---- T-HN-028 理專修改後重檢 ----
def test_T_HN_028_patch_rechecks(client, no_network):
    sid, _ = wang_draft(client)
    pid = sessions.get(sid).proposal.proposal_id
    url = f"/api/proposals/{pid}/sections/s9_followup"
    bad = client.patch(url, json={"text": "這個方案保證獲利，請放心。"})
    assert bad.status_code == 200, bad.text
    assert "R-W13" in bad.json()["compliance"]["blocks"]
    good = client.patch(url, json={"text": "建議每半年檢視一次配置與目標進度。"})
    assert good.json()["compliance"]["block_count"] == 0
