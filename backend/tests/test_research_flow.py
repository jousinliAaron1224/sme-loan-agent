"""流程 E 端到端（mock、斷網）：T-HN-106 註冊與權限、T-HN-113 審稿員唯讀、T-HN-114 客戶版、T-HN-115 發布關卡、
T-HN-116 發布進知識庫、T-HN-118 RS-2026-11 劇本。

主代理還沒接 main.py／workflows／mock_provider 時，本檔的 _wire 先把 router、workflow、mock 分派接上（接好之後是空操作）。
"""
import json

import pytest

from app.main import app
from conftest import events_of, login_as

RID = "RS-2026-11"


def _wire(monkeypatch):
    from app import workflows
    from app.api_research import router
    from app.llm.providers import mock_provider
    from app.workflows.research_report import WORKFLOW
    if not any(getattr(r, "path", "").startswith("/api/research") for r in app.routes):
        app.include_router(router)
    if "research_report" not in workflows.WORKFLOWS:
        monkeypatch.setitem(workflows.WORKFLOWS, "research_report", WORKFLOW)
    import inspect
    if "mock_research" not in inspect.getsource(mock_provider.MockProvider.complete):
        orig = mock_provider.MockProvider.complete

        def complete(self, system, messages, tools):
            from app.llm.providers.mock_research import dispatch
            return dispatch(system, messages, tools) or orig(self, system, messages, tools)
        monkeypatch.setattr(mock_provider.MockProvider, "complete", complete)


@pytest.fixture()
def rs(client, monkeypatch, tmp_path):
    """研究員登入的 client；每個測試前後重置投研、法遵 store 與知識庫。"""
    from app import api_research
    from app.compliance import store as cstore
    monkeypatch.setenv("COMPLIANCE_DIR", str(tmp_path / "compliance"))
    _wire(monkeypatch)
    api_research.reset()
    cstore.get_store()
    login_as(client, "RS01")
    yield client
    api_research.reset()


def post_stream(c, url, body=None):
    return events_of(c.post(url, json=body or {}))


def tools_called(events):
    return [e["tool"] for e in events if e["type"] == "tool_call"]


def checks(events):
    return [e["result"] for e in events if e["type"] == "check_result"]


def drafted(c):
    return post_stream(c, f"/api/research/reports/{RID}/draft")


def sign_case(case_id, conclusion="conditional"):
    """模擬法遵主管核決（流程 C 的簽署 API 由 C 負責；這裡直接改 C 的 store）。"""
    from app.compliance.store import get_store
    st = get_store()
    case = st.case(case_id)
    st.add_version(case_id, [case.current().pages[0] + "\n（法遵修訂）非針對個別客戶之投資建議。"], "revise")
    case.opinion.chosen, case.opinion.signed_by, case.status = conclusion, "法遵主管", "signed"


# ---- T-HN-106 ----
def test_T_HN_106_workflow_and_permissions(rs, client):
    wfs = {w["workflow_id"]: w for w in client.get("/api/workflows").json()}
    assert "research_report" in wfs and "check_research" in wfs["research_report"]["tools"]
    assert "check_compliance" not in wfs["research_report"]["tools"]
    assert client.get("/api/research/reports").status_code == 200
    login_as(client, "A001")   # 理專

    assert client.get("/api/research/reports").status_code == 403
    assert client.post(f"/api/research/reports/{RID}/draft").status_code == 403


# ---- T-HN-118（含 T-HN-113、114、115、116 的端到端部分） ----
def test_T_HN_118_rs_2026_11_mock_end_to_end(rs, no_network):
    c = rs
    ev = drafted(c)
    called = tools_called(ev)
    for t in ("get_market_snapshot", "detect_moves", "get_news", "get_macro", "make_chart", "propose_house_view",
              "write_report_section", "check_research"):
        assert t in called, t
    res = checks(ev)
    assert "R-RS04" in res[0]["blocks"], res[0]["blocks"]
    # 第五份 F-375（T-HN-252）：R-RS06 照樣判定 fail，但嚴重度是 INFO、不算 BLOCK；Agent 照樣補足證據
    rs06 = next(x for x in res[0]["results"] if x["rule_id"] == "R-RS06")
    assert rs06["status"] == "fail" and rs06["severity"] == "INFO" and "R-RS06" not in res[0]["blocks"]
    assert res[-1]["block_count"] == 0, [(r["rule_id"], r["message"]) for r in res[-1]["results"] if r["status"] == "fail"]
    steps = {e["step"] for e in ev if e["type"] == "report_progress"}
    assert steps == set(range(1, 9))
    rep = c.get(f"/api/research/reports/{RID}").json()
    assert rep["status"] == "drafting" and rep["block_count"] == 0
    hv = {i["asset_class"]: i for i in rep["house_view"]["items"]}
    assert hv["ig_bond"]["view_label"] == "加碼" and len(hv["em_equity"]["evidence"]) >= 2

    # 發布前條件不足 → 確認卡不出現
    ev = post_stream(c, f"/api/research/reports/{RID}/publish")
    assert not any(e["type"] == "confirmation_required" for e in ev)

    rv, cl = ready_to_publish_after_draft(c)
    assert len(rv["questions"]) >= 3 and rv["high_count"] >= 1
    assert "CPI" in next(q for q in rv["questions"] if q["severity"] == "high")["question"]
    assert all(s["key"] != "talking_points" for s in cl["client_sections"])
    from app.compliance.store import get_store
    assert any(x.source_workflow == "research_report" for x in get_store().cases())

    # 研究員送主管發布 → 確認卡；研究員自己按確認 → 403；主管確認 → 發布
    ev = post_stream(c, f"/api/research/reports/{RID}/publish")
    card = next(e for e in ev if e["type"] == "confirmation_required")
    assert card["tool"] == "publish_report"
    assert c.get(f"/api/research/reports/{RID}").json()["status"] == "pending_publish"
    assert c.post(f"/api/research/reports/{RID}/publish/decision", json={"approve": True}).status_code == 403
    login_as(c, "RS02")
    ev = post_stream(c, f"/api/research/reports/{RID}/publish/decision", {"approve": True})
    pub = next(e for e in ev if e["type"] == "tool_result" and e["tool"] == "publish_report")
    assert pub["ok"], pub
    rep = c.get(f"/api/research/reports/{RID}").json()
    assert rep["status"] == "published" and rep["locked"]
    assert any(a["action"] == "publish" for a in c.get(f"/api/research/reports/{RID}/audit").json())
    assert c.patch(f"/api/research/reports/{RID}/sections/s2", json={"view_text": "x"}).status_code == 409

    # B 能引用：search_bank_docs 命中 RS-2026-11-*；流程 B 的知識問答帶出處
    from app.tools.search_bank_docs import handler
    hit = handler({"query": "債券 看法"}, None)
    assert any(p["id"].startswith(f"{RID}-") for p in hit["passages"]), [p["id"] for p in hit["passages"]]
    hit = handler({"query": "這個月研究部對債券的看法？"}, None)
    assert hit["passages"] and hit["passages"][0]["id"] == f"{RID}-05"


def ready_to_publish_after_draft(c):
    rv = c.post(f"/api/research/reports/{RID}/review").json()
    for q in rv["questions"]:
        if q["severity"] == "high":
            assert c.post(f"/api/research/reports/{RID}/review/{q['q_id']}/answer",
                          json={"answer": "CPI 仍高但已有降息決定，加碼理由改為降息循環啟動"}).status_code == 200
    cl = c.post(f"/api/research/reports/{RID}/client").json()
    sign_case(cl["compliance"]["case_id"])
    return rv, cl


# ---- T-HN-113 ----
def test_T_HN_113_reviewer_read_only_and_high_blocks_publish(rs):
    from app.tools import request_research_review
    from app.workflows.research_report import reviewer_prompt
    assert request_research_review.REVIEWER_TOOLS == ()
    assert "只提問" in reviewer_prompt() and "不改稿" in reviewer_prompt()
    drafted(rs)
    rv = rs.post(f"/api/research/reports/{RID}/review").json()
    assert rv["source"] == "llm" and rv["high_count"] >= 1
    cl = rs.post(f"/api/research/reports/{RID}/client").json()
    sign_case(cl["compliance"]["case_id"])
    rep = rs.get(f"/api/research/reports/{RID}").json()
    assert any("high" in p for p in rep["publish_problems"])
    ev = post_stream(rs, f"/api/research/reports/{RID}/publish")
    assert not any(e["type"] == "confirmation_required" for e in ev)


# ---- T-HN-114 ----
def test_T_HN_114_client_version(rs):
    drafted(rs)
    cl = rs.post(f"/api/research/reports/{RID}/client").json()
    keys = [s["key"] for s in cl["client_sections"]]
    assert "talking_points" not in keys and "house_view" in keys
    text = json.dumps(cl["client_sections"], ensure_ascii=False)
    for w in ("我們要推", "主推", "話術"):
        assert w not in text
    assert "公開說明書" in text
    from app.compliance.store import get_store
    case = get_store().case(cl["compliance"]["case_id"])
    assert case.source_workflow == "research_report" and case.submitter_dept == "財富管理部投資研究科"
    assert rs.get(f"/api/research/reports/{RID}").json()["status"] == "pending_compliance"
    sign_case(case.case_id)
    rep = rs.post(f"/api/research/reports/{RID}/compliance/sync").json()["report"]
    assert rep["compliance"]["status"] == "signed" and rep["compliance"]["revised"] and "法遵修訂" in rep["client_pages"][0]


def test_T_HN_114_compliance_unavailable_uses_mock(rs, monkeypatch):
    from app.compliance import store as cstore
    drafted(rs)
    monkeypatch.setattr(cstore, "get_store", lambda: (_ for _ in ()).throw(ImportError("C 不在")))
    cl = rs.post(f"/api/research/reports/{RID}/client").json()
    assert cl["compliance"]["status"] == "signed" and cl["compliance"]["conclusion"] == "conditional"


# ---- T-HN-115 ----
def test_T_HN_115_publish_gates(rs):
    from app.tools import research_workbench as rw
    drafted(rs)
    r = rw.get_report(RID)
    probs = rw.publish_problems(r)
    assert any("審稿" in p for p in probs) and any("客戶版" in p for p in probs)
    ready_to_publish_after_draft(rs)
    assert rw.publish_problems(r) == []
    rs.patch(f"/api/research/reports/{RID}/sections/s2", json={"view_text": FORECAST})
    assert any("再跑一次" in p for p in rw.publish_problems(r))
    res = rs.post(f"/api/research/reports/{RID}/check").json()["result"]
    assert "R-RS04" in res["blocks"] and any("BLOCK" in p for p in rw.publish_problems(r))


FORECAST = "我們認為美股科技指數年底可望上看新高。"


def test_T_HN_111_evidence_must_exist(rs):
    drafted(rs)
    r = rs.put(f"/api/research/reports/{RID}/house-view",
               json={"views": [{"asset_class": "usd", "view": "overweight", "reason": "x", "evidence": ["N-99-99", "MC-01"]}]})
    assert r.status_code == 400 and "N-99-99" in r.text


# ---- T-HN-116 ----
def test_T_HN_116_published_report_in_kb_until_reset(rs):
    from app.kb.search import get_kb
    from app.tools.search_bank_docs import handler
    ready_to_publish_after_draft_full(rs)
    login_as(rs, "RS02")
    post_stream(rs, f"/api/research/reports/{RID}/publish/decision", {"approve": True})
    assert RID in {d.doc_id for d in get_kb().documents}
    assert any(p["id"].startswith(RID) for p in handler({"query": "債券 看法"}, None)["passages"])
    rs.post("/api/reset")
    from app import api_research, main
    import inspect
    if "api_research" not in inspect.getsource(main.reset):   # 主代理還沒把 reset 接進 /api/reset
        api_research.reset()
    assert RID not in {d.doc_id for d in get_kb().documents}
    assert not any(p["id"].startswith(RID) for p in handler({"query": "債券 看法"}, None)["passages"])


def ready_to_publish_after_draft_full(c):
    drafted(c)
    ready_to_publish_after_draft(c)
    ev = post_stream(c, f"/api/research/reports/{RID}/publish")
    assert any(e["type"] == "confirmation_required" for e in ev)


def test_home_posters_shape(rs):
    from app.api_research import home_posters
    p = home_posters({"role": "researcher"})
    assert {"market_moves", "report_status", "report_pending"} <= set(p)
    assert p["market_moves"]["num"] >= 1 and p["market_moves"]["link"].startswith("#/research")
