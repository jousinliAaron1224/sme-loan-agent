"""F-294 投研報告引導式工作頁：T-HN-157／158／160／161 的投研部分（變更文件第 10 節）。一律離線（mock）。"""
from __future__ import annotations

import re

import pytest

from conftest import events_of, login_as
from app.guided import engine as gengine

RID = "RS-2026-11"
BASE = f"/api/research/guided/{RID}"
AGENT_VIEWS = {"ig_bond": "加碼", "em_equity": "減碼"}   # mock 起草劇本的觀點（mock_research）


@pytest.fixture()
def rs(client, monkeypatch, tmp_path):
    from app import api_research
    from app.compliance import store as cstore
    monkeypatch.setenv("COMPLIANCE_DIR", str(tmp_path / "compliance"))
    gengine.reset_all()
    api_research.reset()
    cstore.get_store()
    login_as(client, "RS01")
    yield client
    gengine.reset_all()
    api_research.reset()


def ev(client, event, value=None):
    events = events_of(client.post(f"{BASE}/event", json={"event": event, "value": value or {}}))
    assert events[-1]["type"] == "done"
    state = next(e["state"] for e in events if e["type"] == "state")
    return state, [e["message"] for e in events if e["type"] == "error"], events


def open_step(state):
    return next(s for s in state["steps"] if s["open"])


def comp(state, cid):
    return next(c for c in open_step(state)["components"] if c["id"] == cid)


def pick_views(client, state):
    for c in open_step(state)["components"]:
        if c["id"].startswith("view-"):
            prev = re.search(r"上月(.+?)）", c["data"]["label"]).group(1)
            v = AGENT_VIEWS.get(c["data"]["key"], prev if prev in ("加碼", "中立", "減碼") else "中立")
            state, err, _ = ev(client, "select", {"component_id": c["id"], "key": c["data"]["key"], "value": v})
            assert not err
    return state


def to_draft(client):
    s = client.get(BASE).json()
    assert s["at"] == "highlights"
    opts = comp(s, "highlights")["data"]["options"]
    assert opts
    s, _, _ = ev(client, "select", {"component_id": "highlights", "key": "highlights", "value": opts[:2]})
    s, err, _ = ev(client, "next")
    assert not err and s["at"] == "views"
    _, err, _ = ev(client, "next")
    assert err  # T-HN-157：觀點沒選完不能下一步
    s = pick_views(client, s)
    s, err, _ = ev(client, "next")
    assert not err and s["at"] == "draft", err
    return s


def sign_case(case_id):
    from app.compliance.store import get_store
    st = get_store()
    case = st.case(case_id)
    st.add_version(case_id, [case.current().pages[0] + "\n（法遵修訂）非針對個別客戶之投資建議。"], "revise")
    case.opinion.chosen, case.opinion.signed_by, case.status = "conditional", "法遵主管", "signed"


def test_T_HN_161_research_rs_2026_11_walkthrough(rs):
    from app.tools import research_workbench as rw
    s = to_draft(rs)
    assert open_step(s)["can_next"], comp(s, "checks")
    r = rw.get_report(RID)
    hv = {i.asset_class: i.view for i in r.house_view.items}
    assert hv["ig_bond"] == "overweight" and hv["em_equity"] == "underweight"
    s, err, _ = ev(rs, "next")
    assert not err and s["at"] == "review"
    assert len(r.review_questions) >= 3
    # 第五份 F-350（T-HN-236）：審稿意見沒處理完「下一步」照樣可按（原本擋下）
    assert open_step(s)["can_next"] and open_step(s)["bulk"]
    for _ in range(10):
        d = comp(s, "review")["data"]
        if d.get("decision"):
            break
        s, err, _ = ev(rs, "accept", {"component_id": "review", "key": d["key"], "value": "已處理"})
        assert not err
    s, err, _ = ev(rs, "next")
    assert not err and s["at"] == "client"
    assert r.open_high() == 0 and r.compliance.case_id
    s, err, _ = ev(rs, "next")
    # 第五份 F-376：法遵未核決不再停止，改成最後一步的提醒；送出時 publish_report 的發布條件仍在（不呼叫 Agent、回一句中文）
    assert s["at"] == "publish" and open_step(s)["status"] == "current"
    assert any("法遵" in t["text"] and not t["block"] for t in open_step(s)["todo"])
    _, err, _ = ev(rs, "submit")
    assert err and "R-RS" not in err[0]
    sign_case(r.compliance.case_id)
    s, _, _ = ev(rs, "goto", {"step": "client"})
    s, _, _ = ev(rs, "next")
    assert open_step(s)["todo"] == []
    s, err, _ = ev(rs, "submit")
    assert not err and s["stage"] == "submitted"
    assert rw.publish_pending(r) and r.status == "pending_publish"


def test_T_HN_157_research_back_and_stale(rs):
    s = to_draft(rs)
    s, _, _ = ev(rs, "goto", {"step": "views"})
    assert comp(s, "view-ig_bond")["data"]["value"] == "加碼"  # 回上一步保留值
    s, _, _ = ev(rs, "select", {"component_id": "view-ig_bond", "key": "ig_bond", "value": "中立"})
    assert s["steps"][1]["status"] == "current"
    s, _, _ = ev(rs, "goto", {"step": "highlights"})
    s, _, _ = ev(rs, "select", {"component_id": "highlights", "key": "highlights", "value": []})
    assert s["steps"][1]["status"] == "stale" or s["steps"][0]["can_next"] is False


def test_T_HN_158_research_events_do_not_call_model(rs, monkeypatch):
    from app.llm.providers import mock_provider
    calls = []
    orig = mock_provider.MockProvider.complete
    monkeypatch.setattr(mock_provider.MockProvider, "complete",
                        lambda self, *a, **k: calls.append(1) or orig(self, *a, **k))
    s = to_draft(rs)
    n, chat = len(calls), len(s["chat"])
    assert n > 0
    for e, v in (("goto", {"step": "views"}), ("field", {"component_id": "reasons", "field": "usd", "value": "x"}),
                 ("back", {}), ("select", {"option": "x"})):
        s, _, _ = ev(rs, e, v)
    assert len(calls) == n and len(s["chat"]) == chat


def test_T_HN_160_research_agent_text_rules(rs):
    s = to_draft(rs)
    s, _, _ = ev(rs, "next")
    for m in s["chat"]:
        if m["who"] == "agent":
            assert len(m["text"]) <= 60, m["text"]
            assert m["text"].count("？") <= 1
            assert len(m["options"]) in (0, 2, 3, 4)
    for bad in ("detect_moves", "draft_report", "request_research_review", "mock", "LLM"):
        assert bad not in str(s)
