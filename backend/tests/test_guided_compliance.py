"""F-293 法遵檢核引導式工作頁（變更文件 7.4）：T-HN-157、158、160、161 的法遵部分（CP-001 走完、必填、stale、對話規則）。離線（mock）。"""
import re

import pytest

from app.compliance.guided import ACCEPT, FLOW, REJECTS
from app.compliance.store import get_store
from app.guided import engine

OFFICER = {"user_id": "CO01", "role": "compliance_officer", "name": "法遵專員"}
CID = "CP-001"


@pytest.fixture(autouse=True)
def fresh():
    engine.reset_all()
    get_store().reset()
    yield
    engine.reset_all()
    get_store().reset()


def ev(event, value=None):
    out = list(engine.handle(FLOW, CID, OFFICER, event, value))
    errors = [o["message"] for o in out if o["type"] == "error"]
    state = next(o["state"] for o in out if o["type"] == "state")
    return state, errors


def step(state, sid):
    return next(s for s in state["steps"] if s["id"] == sid)


def handle_all():
    """每一項：有建議改法就接受，沒有就不採用。回傳處理的項數。"""
    n = 0
    while True:
        s = engine.open_session(FLOW, CID, OFFICER).to_state()
        comp = step(s, "findings")["components"][0]
        if comp["type"] != "finding":
            return n
        d = comp["data"]
        if ACCEPT in d["actions"]:
            _, err = ev("accept", {"component_id": "finding", "key": d["key"], "value": ACCEPT})
        else:
            _, err = ev("reject", {"component_id": "finding", "key": d["key"], "value": REJECTS[0]})
        assert not err, err
        n += 1


def test_T_HN_161_compliance_cp001_walkthrough():
    s = engine.open_session(FLOW, CID, OFFICER).to_state()
    assert s["at"] == "doc_info" and step(s, "doc_info")["can_next"]
    s, err = ev("next")
    assert not err and s["at"] == "findings"
    case = get_store().case(CID)
    assert len(case.findings) == 10  # 同舊流程「AI 初審」：規則 9＋AI 判讀 1
    first = step(s, "findings")["components"][0]["data"]
    # 第五份 F-351：不顯示燈號與原文框、標題不出現規則代碼；F-350：有未處理項目「下一步」也可以按
    assert first["index"] == 1 and first["total"] == 10 and "quote" not in first and "R-CP" not in first["title"]
    assert step(s, "findings")["can_next"]
    assert handle_all() == 10
    s, err = ev("next")
    assert not err and s["at"] == "disclaimers"
    s, err = ev("next")
    assert not err and s["at"] == "revision"
    assert case.current().no == 2 and case.opinion.block_count == 0
    s, err = ev("next")
    assert not err and s["at"] == "opinion" and step(s, "opinion")["can_next"]
    s, err = ev("submit")
    assert not err and s["stage"] == "submitted"
    assert case.status == "awaiting_sign" and case.opinion.chosen == case.opinion.suggested


def test_T_HN_157_compliance_comment_required_and_stale():
    engine.open_session(FLOW, CID, OFFICER)
    ev("next")
    handle_all()
    ev("next")
    ev("next")
    s, _ = ev("next")
    assert s["at"] == "opinion"
    case = get_store().case(CID)
    other = next(lab for c, lab in (("approve", "同意"), ("conditional", "修改後同意"), ("reject", "不同意"))
                 if c != case.opinion.suggested)
    s, _ = ev("select", {"component_id": "conclusion", "key": "conclusion", "value": other})
    assert not step(s, "opinion")["can_next"]  # 結論跟建議不同 → 意見必填
    s, err = ev("submit")
    assert err and s["stage"] == "drafting"
    s, _ = ev("field", {"component_id": "opinion", "field": "comment", "value": "已與送審單位確認。"})
    assert step(s, "opinion")["can_next"]
    # 回到文件資訊改類型 → 後面的步驟需重新確認
    s, _ = ev("goto", {"step": "doc_info"})
    s, _ = ev("select", {"option": "海報"})
    assert step(s, "findings")["status"] == "stale"


def test_T_HN_158_compliance_events_do_not_add_chat():
    engine.open_session(FLOW, CID, OFFICER)
    s, _ = ev("next")
    n = len(s["chat"])
    d = step(s, "findings")["components"][0]["data"]
    s, _ = ev("reject", {"component_id": "finding", "key": d["key"], "value": REJECTS[1]})
    s, _ = ev("back")
    s, _ = ev("goto", {"step": "findings"})
    assert len(s["chat"]) == n


def test_T_HN_160_compliance_chat_rules():
    engine.open_session(FLOW, CID, OFFICER)
    ev("next")
    handle_all()
    for _ in range(3):
        ev("next")
    list(engine.chat(FLOW, CID, OFFICER, "為什麼保本不行？"))
    s = engine.open_session(FLOW, CID, OFFICER).to_state()
    for m in s["chat"]:
        if m["who"] != "agent":
            continue
        assert len(m["text"]) <= 60, m["text"]
        assert m["text"].count("？") <= 1
        assert len(m["options"]) in (0, 2, 3, 4)
        assert not re.search(r"[a-z_]{6,}|mock|LLM|你|喔|吧|！", m["text"]), m["text"]
