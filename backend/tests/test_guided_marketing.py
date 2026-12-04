"""F-292 行銷企劃引導式工作頁（變更文件 7.3）：T-HN-157、158、160、161 的行銷部分（MK-001 走完、必填、stale、角色、對話規則）。離線（mock）。"""
import re

import pytest

from app.guided import engine
from app.marketing.guided import FLOW
from app.tools import marketing_workbench as mw

ADMIN = {"user_id": "admin", "role": "admin", "name": "管理員"}
PLANNER = {"user_id": "MK01", "role": "marketing_planner", "name": "行銷企劃"}


@pytest.fixture(autouse=True)
def fresh():
    engine.reset_all()
    mw.reset()
    yield
    engine.reset_all()
    mw.reset()


def ev(event, value=None, user=ADMIN, sid="MK-001"):
    out = list(engine.handle(FLOW, sid, user, event, value))
    errors = [o["message"] for o in out if o["type"] == "error"]
    state = next(o["state"] for o in out if o["type"] == "state")
    return state, errors


def step(state, sid):
    return next(s for s in state["steps"] if s["id"] == sid)


def walk_to_copy(user=ADMIN):
    engine.open_session(FLOW, "MK-001", user)
    ev("select", {"component_id": "opps", "value": "OP-01"}, user)
    ev("next", None, user)
    ev("next", None, user)
    s, err = ev("next", None, user)
    assert not err, err
    return s


def test_T_HN_161_marketing_mk001_walkthrough():
    s = engine.open_session(FLOW, "MK-001", ADMIN).to_state()
    assert s["at"] == "opportunity" and step(s, "opportunity")["components"][0]["type"] == "cards"
    s = walk_to_copy()
    assert s["at"] == "copy"
    camp = mw.campaign("MK-001")
    assert camp.funnel.final > 0 and mw.copies_ready(camp)
    s, err = ev("select", {"component_id": "copies", "value": "sms"})
    s, err = ev("next")
    assert not err and s["at"] == "approval"
    assert camp.compliance["status"] == "conditional" and camp.approval["status"] == "approved"
    s, err = ev("next")
    assert not err and s["at"] == "dispatch"
    s, err = ev("submit")
    assert not err and s["stage"] == "submitted"
    assert camp.status == "dispatched" and camp.dispatch["task_count"] > 0
    assert all(x["status"] == "done" for x in s["steps"])


def test_T_HN_157_marketing_required_back_stale():
    engine.open_session(FLOW, "MK-001", ADMIN)
    s, err = ev("next")  # 預設已帶入活動的商機 OP-01
    assert not err and s["at"] == "goal"
    s, err = ev("next")
    assert s["at"] == "audience"
    final = mw.campaign("MK-001").funnel.final
    s, err = ev("next")
    # 第五份 F-350：主打預設第一個預檢通過的通路，「下一步」可以按（等於採用）
    assert s["at"] == "copy" and step(s, "copy")["can_next"]
    # 回上一步改預算 → 客群結果要重新確認
    s, _ = ev("goto", {"step": "goal"})
    s, _ = ev("field", {"component_id": "goal", "field": "budget", "value": "200000"})
    assert mw.campaign("MK-001").budget == 200000
    assert step(s, "audience")["status"] == "stale"
    assert mw.campaign("MK-001").funnel.final == final


def test_T_HN_157_marketing_planner_stops_before_dispatch():
    walk_to_copy(PLANNER)
    ev("select", {"component_id": "copies", "value": "line"}, PLANNER)
    s, err = ev("next", None, PLANNER)
    # 第五份 F-350：中間步驟不擋；主管核准與角色改在派發（最後一步）擋
    assert s["at"] == "approval" and step(s, "approval")["can_next"]
    assert mw.campaign("MK-001").approval.get("status") != "approved"
    s, err = ev("next", None, PLANNER)
    assert not err and s["at"] == "dispatch" and not step(s, "dispatch")["can_next"]
    s, err = ev("submit", None, PLANNER)
    assert err and s["stage"] == "drafting" and mw.campaign("MK-001").status != "dispatched"


def test_T_HN_158_marketing_events_do_not_add_chat():
    s = engine.open_session(FLOW, "MK-001", ADMIN).to_state()
    n = len(s["chat"])
    s, _ = ev("select", {"component_id": "opps", "value": "OP-02"})
    s, _ = ev("select", {"component_id": "opps", "value": "OP-01"})
    assert len(s["chat"]) == n
    s, _ = ev("next")
    assert len(s["chat"]) == n + 1


def test_T_HN_160_marketing_chat_rules():
    walk_to_copy()
    ev("select", {"component_id": "copies", "value": "sms"})
    ev("next")
    s, _ = ev("next")
    list(engine.chat(FLOW, "MK-001", ADMIN, "名單為什麼排除這些人？"))
    s = engine.open_session(FLOW, "MK-001", ADMIN).to_state()
    for m in s["chat"]:
        if m["who"] != "agent":
            continue
        assert len(m["text"]) <= 60, m["text"]
        assert m["text"].count("？") <= 1
        assert len(m["options"]) in (0, 1, 2, 3, 4)  # 第五份 F-344：拿掉「採用」「確認」後可以只剩 1 個選項
        assert not re.search(r"[a-z_]{6,}|mock|LLM|你|喔|吧|！", m["text"]), m["text"]


def test_T_HN_264_restart_after_dispatch_can_dispatch_again(client):
    """派發後按「重新開始」：活動回到初始，再走一次派發按鈕可以按（Brian 錄影時遇到按鈕停用）。"""
    import json as _json

    def ev(name):
        r = client.post("/api/marketing/guided/MK-001/event", json={"event": name})
        evs = [_json.loads(l) for l in r.text.splitlines() if l.strip()]
        return next(e["state"] for e in reversed(evs) if e.get("state"))

    def walk():
        st = client.get("/api/marketing/guided/MK-001").json()
        for _ in range(8):
            cur = next(s for s in st["steps"] if s["open"])
            if cur["final"]:
                return st, cur
            st = ev("next")
        raise AssertionError("走不到最後一步")

    _, cur = walk()
    assert cur["can_next"]
    assert ev("submit")["stage"] == "submitted"
    ev("restart")
    _, cur = walk()
    assert cur["id"] == "dispatch" and cur["can_next"]
    assert ev("submit")["stage"] == "submitted"
