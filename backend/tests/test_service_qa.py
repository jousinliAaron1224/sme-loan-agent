"""流程 F 客服品質（README 第 18 節）：T-HN-119～T-HN-125。

主代理還沒把 router、workflow、mock 分派接進 main.py／workflows／mock_provider 時，fixture 先在測試裡接上（接好後自動跳過）。
"""
from __future__ import annotations

import inspect
import json

import pytest

from conftest import events_of, login_as
from app.service_qa import engine
from app.service_qa.masking import find_unmasked, mask_text
from app.service_qa.rules import QAError, compute_risk, compute_score, run_scorecard
from app.service_qa.store import get_store, reset_store

ROLES = {"spk_0": "客服", "spk_1": "客戶"}
META = {"topic": "查詢扣款", "duration": 100, "agent_name": "陳怡君（虛構）", "employee_no": "1021"}


@pytest.fixture()
def sqa(client, monkeypatch):
    from app.main import app
    from app.workflows import WORKFLOWS
    from app.workflows.service_qa import WORKFLOW
    from app.llm.providers import mock_provider
    if "service_qa" not in WORKFLOWS:
        monkeypatch.setitem(WORKFLOWS, "service_qa", WORKFLOW)
    if not any(getattr(r, "path", "").startswith("/api/service-qa") for r in app.routes):
        from app.api_service_qa import router
        app.include_router(router)
    if "mock_service_qa" not in inspect.getsource(mock_provider.MockProvider.complete):
        original = mock_provider.MockProvider.complete

        def complete(self, system, messages, tools):
            if any(t.name == "run_scorecard" for t in tools):
                from app.llm.providers.mock_service_qa import complete as sqa_complete
                return sqa_complete(system, messages, tools)
            return original(self, system, messages, tools)
        monkeypatch.setattr(mock_provider.MockProvider, "complete", complete)
    reset_store()
    login_as(client, "SQ01")
    yield client
    reset_store()


def _run_batch(client) -> list[dict]:
    return events_of(client.post("/api/service-qa/batch/run", json={}))


def _rules(segments, meta=None):
    st = get_store()
    return {r.rule_id: r for r in run_scorecard(segments, ROLES, {**META, **(meta or {})}, st.scorecard, st.policy,
                                                st.banned_phrases)}


def seg(speaker, start, text, end=None):
    return {"speaker": speaker, "start": start, "end": end if end is not None else start + 5, "text": text}


# ---------------------------------------------------------------- T-HN-119
def test_T_HN_119_workflow_and_permissions(sqa, client):
    assert "service_qa" in [w["workflow_id"] for w in client.get("/api/workflows").json()]
    assert client.get("/api/service-qa/calls").status_code == 200
    login_as(client, "A001")  # 理專
    for method, path in (("get", "/api/service-qa/calls"), ("get", "/api/service-qa/calls/QA-01"),
                         ("post", "/api/service-qa/batch/run"), ("post", "/api/service-qa/calls/QA-03/escalate")):
        assert getattr(client, method)(path).status_code == 403, path
    assert client.post("/api/sessions", json={"customer_id": "QA-01", "workflow_id": "service_qa"}).status_code == 403


# ---------------------------------------------------------------- T-HN-120
GOOD = [seg("spk_0", 0, "您好，示範銀行客服中心，我是陳怡君，工號 1021，很高興為您服務。"),
        seg("spk_1", 6, "我想查一筆扣款。"),
        seg("spk_0", 12, "先幫您核對身分，請問您的身分證字號和出生年月日？"),
        seg("spk_1", 18, "FAKE-ID-A123456789，七十年一月一日。"),
        seg("spk_0", 24, "身分核對完成，最近一筆是 1,280 元的餐廳消費。"),
        seg("spk_0", 75, "請問這樣有解決您的問題嗎？", 85),
        seg("spk_0", 86, "請問還有其他需要為您服務的地方嗎？", 100)]


def test_T_HN_120_all_rules_pass_on_good_call():
    r = _rules(GOOD)
    assert {k: v.status for k, v in r.items()} == {"R-QA01": "pass", "R-QA02": "pass", "R-QA03": "pass",
                                                   "R-QA04": "pass", "R-QA05": "pass", "R-QA06": "pass"}


@pytest.mark.parametrize("rule_id, idx, text", [
    ("R-QA01", 0, "您好，示範銀行客服中心，請問有什麼需要？"),
    ("R-QA03", 4, "身分核對完成，這檔基金保證獲利，最近一筆是 1,280 元。"),
    ("R-QA04", 6, "好的，再見。"),
    ("R-QA06", 4, "身分核對完成，您的帳號是 FAKE-ACCT-0123456789012。"),
])
def test_T_HN_120_each_rule_triggers(rule_id, idx, text):
    segs = [dict(s) for s in GOOD]
    segs[idx] = {**segs[idx], "text": text}
    r = _rules(segs)[rule_id]
    assert r.status == "fail" and r.time == segs[idx]["start"] and r.quote
    assert not find_unmasked(r.public())


def test_T_HN_120_qa02_account_info_before_verification():
    st = get_store()
    r = _rules(st.raw_segments("QA-02"), st.meta("QA-02"))["R-QA02"]
    assert r.status == "fail" and r.major and r.time == 15.5 and "最近一筆" in r.quote
    segs = [GOOD[0], seg("spk_0", 6, "您最近一筆刷卡是 3,960 元。"), *GOOD[2:]]
    assert _rules(segs)["R-QA02"].status == "fail"
    assert _rules([GOOD[0], GOOD[5], GOOD[6]])["R-QA02"].status == "na"  # 沒談帳務：不適用（算通過）


def test_T_HN_120_r_qa05_trigger_and_not():
    segs = GOOD[:5] + [seg("spk_0", 40, "另外我們有一檔高收益債基金，配息很好。")] + GOOD[5:]
    assert _rules(segs)["R-QA05"].status == "suspect"  # 程式觸發，等 AI 確認
    disclosed = GOOD[:5] + [seg("spk_0", 40, "我們有基金，但投資有風險，可能虧損，有興趣請理專跟您說明。")] + GOOD[5:]
    assert _rules(disclosed)["R-QA05"].status == "pass"
    asked = [GOOD[0], seg("spk_1", 6, "我想問基金。"), *GOOD[2:5], seg("spk_0", 40, "這檔基金…"), *GOOD[5:]]
    assert _rules(asked)["R-QA05"].status == "na"
    assert _rules(segs, {"topic": "基金申購"})["R-QA05"].status == "na"


# ---------------------------------------------------------------- T-HN-121
def test_T_HN_121_score_is_weight_sum_and_ai_cannot_change_it():
    st = get_store()
    c = engine.run_rules("QA-06")
    weights = {r["rule_id"]: r["weight"] for r in st.scorecard["rules"]}
    assert c.score == compute_score(c.rules) == sum(weights[r.rule_id] for r in c.rules if r.status != "fail") == 80
    before = c.score
    engine.add_finding("QA-06", "attitude", "好的，再見", "01:10", "結束得太快，沒有確認客戶是否還有問題。")
    assert c.score == before
    c3 = engine.run_rules("QA-03")
    assert c3.score == 80  # R-QA05 suspect 不扣
    engine.add_finding("QA-03", "improper_sales", "另外跟您分享", "02:18", "主動推銷基金。")
    assert c3.score == 60 and next(r for r in c3.rules if r.rule_id == "R-QA05").status == "fail"
    engine.run_rules("QA-01")
    engine.add_finding("QA-01", "improper_sales", "掛失已經完成", "01:40", "測試：程式沒觸發的段落")
    assert get_store().call("QA-01").score == 100  # 程式沒觸發 R-QA05 的段落：AI 說推銷也不扣分
    from app.tools.registry import load_tools
    props = load_tools()["add_qa_finding"].input_schema["properties"]
    assert not any("score" in k for k in props)


def test_T_HN_121_risk_levels():
    st = get_store()
    neg = [{"is_negative": True}] * 3
    assert compute_risk(GOOD, ROLES, [], [], st.policy).level == "low"
    assert compute_risk(GOOD, ROLES, neg, [], st.policy).level == "medium"
    complain = GOOD + [seg("spk_1", 90, "我要去評議中心投訴")]
    assert compute_risk(complain, ROLES, neg, [], st.policy).level == "high"
    assert compute_risk(complain, ROLES, [], [], st.policy).level == "medium"


# ---------------------------------------------------------------- T-HN-122
def test_T_HN_122_finding_must_match_transcript():
    engine.run_rules("QA-04")
    with pytest.raises(QAError, match="不在逐字稿"):
        engine.add_finding("QA-04", "unresolved", "我保證明天一定到帳", "01:30", "編的原句")
    with pytest.raises(QAError, match="對不上"):
        engine.add_finding("QA-04", "unresolved", "這個我這邊沒辦法確定", "00:10", "時間錯")
    c = get_store().call("QA-04")
    assert len(c.unverified) == 2 and not c.findings
    f = engine.add_finding("QA-04", "unresolved", "這個我這邊沒辦法確定", "01:30", "沒給處理時間。")
    assert f.seg_id == 8 and f.affects == "risk"


# ---------------------------------------------------------------- T-HN-123
def test_T_HN_123_masking(sqa, client, tmp_path, monkeypatch):
    log = tmp_path / "audit.jsonl"
    monkeypatch.setenv("AUDIT_LOG", str(log))
    assert mask_text("FAKE-ACCT-0123456789012") == "FAKE-ACCT-*********9012"
    events = _run_batch(client)
    payload = [client.get("/api/service-qa/calls").json()]
    payload += [client.get(f"/api/service-qa/calls/QA-0{i}").json() for i in range(1, 7)]
    r = client.post("/api/service-qa/calls/QA-03/escalate")
    assert r.status_code == 200
    payload.append(r.json())
    assert not find_unmasked(events) and not find_unmasked(payload)
    assert not find_unmasked(log.read_text(encoding="utf-8"))
    qa05 = payload[5]
    assert any("FAKE-ACCT-" in s["text"] for s in qa05["segments"])  # 有遮罩後的帳號


# ---------------------------------------------------------------- T-HN-124
def test_T_HN_124_send_coaching_needs_supervisor_and_escalate(sqa, client):
    _run_batch(client)
    ev = events_of(client.post("/api/service-qa/calls/QA-02/coaching/send"))
    card = next(e for e in ev if e["type"] == "confirmation_required")
    assert card["tool"] == "send_coaching" and ev[-1]["status"] == "awaiting_confirmation"
    sid = card["session_id"]
    login_as(client, "A001")  # 非客服主管按確認 → 403（main 接了 check_action_role）或工具拒絕
    r = client.post(f"/api/actions/{card['action_id']}", json={"session_id": sid, "approve": True})
    assert r.status_code == 403 or not next(e for e in events_of(r) if e["type"] == "tool_result")["ok"]
    login_as(client, "SQ01")
    assert client.get("/api/service-qa/calls/QA-02").json()["coaching"]["status"] == "draft"
    ev = events_of(client.post("/api/service-qa/calls/QA-02/coaching/send"))
    card = next(e for e in ev if e["type"] == "confirmation_required")
    ev = events_of(client.post(f"/api/actions/{card['action_id']}", json={"session_id": card["session_id"], "approve": True}))
    sent = next(e for e in ev if e["type"] == "coaching_sent")
    assert sent["coaching"]["status"] == "sent" and sent["coaching"]["sent_by"] == "何主管（虛構）"
    assert ev[-1]["status"] == "completed"
    assert client.patch("/api/service-qa/calls/QA-02/coaching", json={"note": "改"}).status_code == 409

    from app.compliance.store import get_store as cp_store
    before = len(cp_store().cases())
    assert client.post("/api/service-qa/calls/QA-01/escalate").status_code == 409  # 沒有不當推銷
    r = client.post("/api/service-qa/calls/QA-03/escalate").json()
    cases = cp_store().cases()
    assert len(cases) == before + 1
    case = cases[-1]
    assert case.case_id == r["case_id"] and case.source_workflow == "service_qa"
    text = "\n".join(case.current().pages)
    assert "不太會虧" in text and "高收益債基金" in text
    assert r["call"]["escalation"]["case_id"] == case.case_id


def test_T_HN_124_patch_coaching(sqa, client):
    _run_batch(client)
    d = client.get("/api/service-qa/calls/QA-06").json()
    items = d["coaching"]["items"]
    items[0]["example"] = "您好，示範銀行客服中心，我是陳怡君，工號 1021。"
    r = client.patch("/api/service-qa/calls/QA-06/coaching", json={"items": items, "note": "下次記得報工號"})
    assert r.status_code == 200
    c = r.json()["coaching"]
    assert c["edited_by_human"] and c["note"] == "下次記得報工號" and c["items"][0]["example"].endswith("1021。")


# ---------------------------------------------------------------- T-HN-125
def test_T_HN_125_mock_batch_end_to_end(sqa, client, no_network):
    events = _run_batch(client)
    assert events[-1] == {"type": "done", "status": "completed"}
    scored = {e["call"]["call_id"]: e["call"] for e in events if e["type"] == "call_scored"}
    assert list(scored) == ["QA-01", "QA-02", "QA-03", "QA-04", "QA-05", "QA-06"]
    steps = [e["step"] for e in events if e["type"] == "qa_progress" and e["call_id"] == "QA-03" and e["done"]]
    assert steps == ["transcript", "scorecard", "sentiment", "findings", "score", "coaching"]
    score = {k: v["score"] for k, v in scored.items()}
    assert score == {"QA-01": 100, "QA-02": 70, "QA-03": 60, "QA-04": 90, "QA-05": 90, "QA-06": 80}
    assert scored["QA-02"]["failed_rules"] == ["R-QA02"] and scored["QA-02"]["major_fail"]
    assert scored["QA-03"]["failed_rules"] == ["R-QA03", "R-QA05"] and scored["QA-03"]["has_misselling"]
    assert scored["QA-04"]["risk"] == "高" and scored["QA-04"]["needs_callback"]
    assert scored["QA-05"]["failed_rules"] == ["R-QA06"]
    assert scored["QA-01"]["risk"] == "低" and scored["QA-01"]["coaching_status"] == "none"
    assert all(scored[k]["coaching_status"] == "draft" for k in ("QA-02", "QA-03", "QA-04", "QA-05", "QA-06"))
    s = next(e for e in events if e["type"] == "batch_done")["summary"]
    assert s["avg_score"] == round(490 / 6, 1) and s["scored"] == 6
    assert [c["call_id"] for c in s["callbacks"]] == ["QA-04"]
    assert s["top_issues"][0] == {"rule_id": "R-QA04", "label": "結尾", "count": 2}
    assert {p["rule_id"]: p["passed"] for p in s["pass_rates"]}["R-QA05"] == 5
    d3 = client.get("/api/service-qa/calls/QA-03").json()
    r5 = next(r for r in d3["rules"] if r["rule_id"] == "R-QA05")
    assert r5["time_label"] == "02:18" and r5["confirmed_by"]
    assert next(r for r in d3["rules"] if r["rule_id"] == "R-QA03")["time_label"] == "02:31"
    assert d3["coaching"]["items"] and all(i["example"] for i in d3["coaching"]["items"])
    d4 = client.get("/api/service-qa/calls/QA-04").json()
    assert d4["risk_detail"]["unresolved"] and d4["risk_detail"]["level"] == "高"
    assert d4["sentiment"]["mode"] == "mock" and d4["sentiment"]["negative_count"] == 5
    # 首頁海報（給 home.py 接）
    from app.api_service_qa import home_posters, home_todos
    p = home_posters({"user_id": "SQ01", "role": "service_supervisor"})
    assert p["callbacks"]["num"] == 1 and p["qa_summary"]["num"] == round(490 / 6, 1)
    assert any("QA-03" in t["title"] for t in home_todos({"role": "service_supervisor"}))
    # 問 AI
    sid = client.get("/api/service-qa/calls/QA-03").json()["session_id"]
    ev = events_of(client.post("/api/chat", json={"session_id": sid, "message": "這通為什麼算不當推銷？"}))
    msg = next(e for e in ev if e["type"] == "message")["text"]
    assert "R-QA05" in msg and "02:18" in msg
    json.dumps(events, ensure_ascii=False)
