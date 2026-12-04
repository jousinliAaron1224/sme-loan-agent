"""財管建議書引導式工作頁（F-290，變更文件 7.1）的 T-HN-155～163 財管部分。一律離線（mock）。

T-HN-161 結果跟舊流程一致：王建民 BLOCK 修正後通過、送出覆核；陳怡君停在步驟 1；林美華只有 RR2 以內方案
T-HN-157 必填未完成不能下一步；回上一步保留值；改已完成步驟 → 後面 stale；stopped 不能往下
T-HN-158 field／select／goto／back 不呼叫工具與閘道、不新增對話；next 只新增一則
T-HN-160 Agent 訊息 ≤ 60 字、最多一個問號、選項 0 或 2～4 個
T-HN-159 送出沒確認不能送
T-HN-155 畫面文字沒有工具英文名、JSON、mock（後端部分）
"""
import json

import pytest

from app.guided import engine
from app.llm.providers import mock_wealth
from app.tools.registry import load_tools
from app.wealth import guided_mock as gm
from app.wealth.guided import FLOW

USER = {"user_id": "u-advisor-test", "role": "advisor", "name": "周理專（虛構）"}


@pytest.fixture(autouse=True)
def _clean(client):
    engine.reset_all()
    yield
    engine.reset_all()


def ev(cid, event, value=None):
    out = list(engine.handle(FLOW, cid, USER, event, value or {}))
    errors = [e["message"] for e in out if e["type"] == "error"]
    state = next(e["state"] for e in out if e["type"] == "state")
    return state, errors


def state_of(cid):
    return engine.open_session(FLOW, cid, USER).to_state()


def step(state, sid):
    return next(s for s in state["steps"] if s["id"] == sid)


def walk_wang(plan_label="方案二", stop_at=None):
    cid = "W001"
    state_of(cid)
    ev(cid, "select", {"option": "退休提領", "step": "purpose"})
    s, err = ev(cid, "next")
    assert not err
    if stop_at == "health":
        return s
    ev(cid, "select", {"component_id": "focus", "value": "全部列入"})
    s, err = ev(cid, "next")
    assert not err
    if stop_at == "plan":
        return s
    ev(cid, "select", {"option": plan_label, "step": "plan"})
    s, err = ev(cid, "next")
    assert not err
    if stop_at == "compliance":
        return s
    ev(cid, "select", {"option": "已確認客戶理解風險並同意", "step": "compliance"})
    s, err = ev(cid, "next")
    assert not err, err
    if stop_at == "proposal":
        return s
    ev(cid, "select", {"component_id": "confirm", "value": "確認"})
    s, err = ev(cid, "next")
    assert not err, err
    return s


def test_T_HN_161_wealth_wang_block_fixed_then_submit():
    s = walk_wang()
    assert s["at"] == "submit"
    sess = engine.open_session(FLOW, "W001", USER)
    p = sess.ctx["session"].proposal
    first, last = p.compliance_history[0], p.compliance_history[-1]
    assert first["block_count"] > 0 and "GR-OUTPUT" in first["blocks"], "第一版初稿的過度承諾要被攔下"
    assert last["block_count"] == 0 and p.unaddressed_warns() == []
    assert any("擋下" in line for line in step(s, "compliance")["ai_did"])
    ev("W001", "select", {"component_id": "submit_confirm", "value": "確認送出"})
    s, err = ev("W001", "submit")
    assert not err, err
    assert s["stage"] == "submitted" and p.status == "pending_review" and p.locked
    assert "已送出主管覆核" in s["chat"][-1]["text"]


def test_T_HN_161_wealth_plan1_rr5_switched_to_in_limit_plan():
    s = walk_wang(plan_label="方案一", stop_at="compliance")
    sess = engine.open_session(FLOW, "W001", USER)
    p = sess.ctx["session"].proposal
    assert {"R-W02", "R-W06"} <= set(p.compliance_history[0]["blocks"])
    assert p.compliance_history[-1]["block_count"] == 0
    assert p.plans[p.recommended_plan_id]["name"].startswith("方案二")


def test_T_HN_157_wealth_kyc_expired_stops():
    s = state_of("W002")
    st = step(s, "purpose")
    assert st["status"] == "stopped" and "KYC 已於 2026-06-01 到期" in st["stop_reason"]
    assert st["stop_actions"][0]["label"] == "通知客戶重做 KYC"
    s, err = ev("W002", "next")
    assert err and s["at"] == "purpose"
    s, err = ev("W002", "accept", {"action": "notify_kyc"})
    assert not err


def test_T_HN_161_wealth_lin_only_low_risk_plans():
    cid = "W003"
    state_of(cid)
    ev(cid, "select", {"option": "子女教育金", "step": "purpose"})
    ev(cid, "next")
    ev(cid, "select", {"component_id": "focus", "value": "只列紅黃燈"})
    s, err = ev(cid, "next")
    assert not err and s["at"] == "plan"
    cards = next(c for c in step(s, "plan")["components"] if c["id"] == "plan_cards")["data"]["items"]
    assert cards and all(dict(map(tuple, c["nums"]))["最高 RR"] in ("RR1", "RR2") for c in cards)
    assert "不提高風險" in s["chat"][-1]["text"]


def test_T_HN_157_wealth_required_back_and_stale():
    cid = "W001"
    s = state_of(cid)
    assert step(s, "purpose")["can_next"] is False
    s, err = ev(cid, "next")
    assert err and s["at"] == "purpose"
    ev(cid, "select", {"option": "退休提領", "step": "purpose"})
    ev(cid, "next")
    s, err = ev(cid, "back")
    assert s["at"] == "purpose"
    form = next(c for c in step(s, "purpose")["components"] if c["id"] == "purpose_form")
    assert dict((f["key"], f["value"]) for f in form["data"]["fields"])["monthly_withdrawal"] == 40000
    walk_wang(stop_at="plan")
    s, _ = ev(cid, "goto", {"step": "purpose"})
    s, err = ev(cid, "field", {"component_id": "purpose_form", "field": "monthly_withdrawal", "value": 50000})
    assert not err
    assert step(s, "health")["status"] == "stale"


def test_T_HN_158_wealth_value_events_do_not_call_tools_or_chat(monkeypatch):
    walk_wang(stop_at="plan")
    calls = []
    tools = load_tools()
    for name, t in tools.items():
        monkeypatch.setattr(t, "handler", (lambda h, n: lambda a, c: calls.append(n) or h(a, c))(t.handler, name))
    from app.llm import gateway
    monkeypatch.setattr(gateway, "get_gateway", lambda *a, **k: (_ for _ in ()).throw(AssertionError("閘道不該被呼叫")))
    n = len(state_of("W001")["chat"])
    ev("W001", "select", {"component_id": "plan_cards", "value": "P2"})
    ev("W001", "back")
    ev("W001", "goto", {"step": "plan"})
    ev("W001", "field", {"component_id": "purpose_form", "field": "years", "value": 10})
    s = state_of("W001")
    assert calls == [] and len(s["chat"]) == n
    s, err = ev("W001", "next")
    assert not err and len(s["chat"]) == n + 1


def _check_msg(m):
    assert len(m["text"]) <= 60, m["text"]
    assert m["text"].count("？") + m["text"].count("?") <= 1, m["text"]
    assert len(m["options"]) == 0 or 2 <= len(m["options"]) <= 4, m


def test_T_HN_160_wealth_chat_format():
    walk_wang()
    s = state_of("W001")
    for m in s["chat"]:
        if m["who"] == "agent":
            _check_msg(m)
    for m in state_of("W002")["chat"]:
        _check_msg(m)


def test_T_HN_159_155_wealth_submit_needs_confirm_and_no_code_on_screen():
    s = walk_wang()
    s, err = ev("W001", "submit")
    assert err and s["stage"] == "drafting"
    text = json.dumps(s, ensure_ascii=False)
    screen = json.dumps([{k: st[k] for k in ("title", "summary", "ai_did", "stop_reason")} for st in s["steps"]]
                        + [p.get("label", "") + p.get("activity", "") for p in s["progress"]]
                        + [m["text"] for m in s["chat"]], ensure_ascii=False)
    for name in load_tools():
        assert name not in screen, name
    for bad in ("mock", "LLM：", "CLOUD_MODE", "{\\\""):
        assert bad not in screen
    for word in ("你", "老闆", "！"):
        assert word not in screen
    assert text


def test_T_HN_161_wealth_plans_match_old_script_and_chat_does_not_advance():
    assert gm.WANG_PLAN_1 == mock_wealth.WANG_PLAN_1 and gm.WANG_PLAN_2 == mock_wealth.WANG_PLAN_2
    assert gm.GENERIC_PLANS == mock_wealth.GENERIC_PLANS
    walk_wang(stop_at="plan")
    before = state_of("W001")
    out = list(engine.chat(FLOW, "W001", USER, "為什麼 RR5 不行？"))
    s = next(e["state"] for e in out if e["type"] == "state")
    assert s["at"] == before["at"] and "RR4" in s["chat"][-1]["text"]
