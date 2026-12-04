"""流程 D 行銷企劃：Agent、工具、API、劇本（T-HN-092、T-HN-099～105）。用正式的 data/marketing 與 marketing/store。

主代理還沒接 main.py／workflows／mock_provider 時，`wired` fixture 先在測試裡接上（接過就什麼都不做）。
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from conftest import events_of, login_as

REPO = Path(__file__).resolve().parents[2]


@pytest.fixture()
def wired(client, monkeypatch):
    from app import main, workflows
    from app.api_marketing import router
    from app.llm.providers import mock_provider
    from app.tools import marketing_workbench as mw
    from app.workflows.marketing_campaign import WORKFLOW
    if "marketing_campaign" not in workflows.WORKFLOWS:
        monkeypatch.setitem(workflows.WORKFLOWS, "marketing_campaign", WORKFLOW)
    if not any(getattr(r, "path", "").startswith("/api/marketing") for r in main.app.router.routes):
        main.app.include_router(router)
    if "mock_marketing" not in Path(mock_provider.__file__).read_text(encoding="utf-8"):
        original = mock_provider.MockProvider.complete

        def complete(self, system, messages, tools):
            if any(t.name == "draft_copy" for t in tools):
                from app.llm.providers.mock_marketing import complete as mk
                return mk(system, messages, tools)
            return original(self, system, messages, tools)
        monkeypatch.setattr(mock_provider.MockProvider, "complete", complete)
    from app.compliance.store import get_store
    get_store().reset()
    mw.reset()
    yield client
    mw.reset()


def _run(client, message: str | None = None, cid: str = "MK-001") -> list[dict]:
    return events_of(client.post(f"/api/marketing/campaigns/{cid}/run", json={"message": message} if message else {}))


def _card(events) -> dict:
    return next(e for e in events if e["type"] == "confirmation_required")


def _confirm(client, action_id: str, cid: str = "MK-001", approve: bool = True):
    return client.post(f"/api/marketing/campaigns/{cid}/actions/{action_id}", json={"approve": approve})


def _ctx(cid: str = "MK-001", role: str = "marketing_planner"):
    from app.agent.session import Session
    from app.main import store
    from app.tools.registry import ToolContext
    s = Session(session_id="t", customer_id=cid, workflow_id="marketing_campaign")
    s.actor = {"user_id": "MK01", "name": "蔡企劃（虛構）", "role": role}
    return ToolContext(store=store, customer_id=cid, session=s)


def _tool(name):
    from app.tools.registry import load_tools
    return load_tools()[name]


def _plan_ready(ctx):
    """不經模型，直接把 MK-001 做到「文案都通過」。"""
    from app.llm.providers.mock_marketing import DEFAULT_CONDITIONS, FIRST_DRAFT, _fix
    from app.tools import marketing_workbench as mw
    _tool("get_campaign").handler({}, ctx)
    _tool("build_segment").handler({"conditions": DEFAULT_CONDITIONS}, ctx)
    _tool("screen_audience").handler({}, ctx)
    _tool("estimate_campaign").handler({}, ctx)
    product = mw.product("WP-004")
    for ch in mw.CHANNELS:
        text = FIRST_DRAFT[ch].format(name=product["name"], pid="WP-004", rr=2, currency="美元")
        for _ in range(3):
            r = _tool("draft_copy").handler({"channel": ch, "text": text}, ctx)
            if r["status"] == "saved":
                break
            text = _fix(ch, text, r["blocks"])
        assert r["status"] == "saved", (ch, r)
    return mw.campaign(ctx.customer_id)


# ---------------------------------------------------------------- T-HN-092
def test_T_HN_092_registered_and_permissions(wired):
    client = wired
    assert any(w["workflow_id"] == "marketing_campaign" for w in client.get("/api/workflows").json())
    assert client.get("/api/marketing/campaigns").status_code == 200          # 管理員
    login_as(client, "A001")                                                   # 理專：不能用行銷 API
    assert client.get("/api/marketing/campaigns").status_code == 403
    assert client.post("/api/marketing/campaigns/MK-001/run", json={}).status_code == 403
    assert client.get("/api/marketing/tasks").status_code == 200
    login_as(client, "MK01")                                                   # 行銷企劃：不能讀理專任務
    assert client.get("/api/marketing/campaigns").status_code == 200
    assert client.get("/api/marketing/opportunities").status_code == 200
    assert client.get("/api/marketing/products").json()[0].keys() == {"product_id", "name", "rr"}
    assert client.get("/api/marketing/tasks").status_code == 403
    r = client.patch("/api/marketing/campaigns/MK-001", json={"name": "年底定存・測試", "budget": 200000})
    assert r.status_code == 200 and r.json()["title"] == "年底定存・測試" and r.json()["product_rr"] == 2
    login_as(client, "CP01")
    assert client.get("/api/marketing/campaigns/MK-001").status_code == 403


# ---------------------------------------------------------------- T-HN-099
def test_T_HN_099_plan_numbers_traced(wired):
    from app.llm.providers.mock_marketing import DEFAULT_CONDITIONS
    ctx = _ctx()
    _tool("get_campaign").handler({}, ctx)
    seg = _tool("build_segment").handler({"conditions": DEFAULT_CONDITIONS}, ctx)
    bad = _tool("write_plan_section").handler({"section_id": "background", "text": "預估可新增 98,765 萬資產。"}, ctx)
    assert bad["status"] == "rejected" and any(p["kind"] == "number" for p in bad["problems"])
    ok = _tool("write_plan_section").handler({"section_id": "background", "text": f"符合條件 {seg['count']} 位。"}, ctx)
    assert ok["status"] == "saved"
    banned = _tool("write_plan_section").handler({"section_id": "risks", "text": "本商品保證獲利。"}, ctx)
    assert banned["status"] == "rejected" and banned["problems"][0]["kind"] == "phrase"
    assert _tool("write_plan_section").handler({"section_id": "screening", "text": "x"}, ctx)["status"] == "rejected"


# ---------------------------------------------------------------- T-HN-100
def test_T_HN_100_copy_precheck(wired):
    from app.tools.marketing_workbench import precheck
    line = precheck("line", "【示範銀行】穩穩領息的配置，歡迎預約理專。不想再收到行銷訊息，請點選「拒收行銷訊息」。")
    assert not line["ok"] and any(r["rule_id"] == "R-CP01" for r in line["results"])
    sms = precheck("sms", "【示範銀行】您的定存將到期，歡迎預約理專健診。")
    assert not sms["ok"] and any(r["rule_id"] == "R-MK10" for r in sms["results"])
    assert precheck("sms", "【示範銀行】您的定存將到期，歡迎預約理專健診，拒收請回覆N")["ok"]
    long = precheck("sms", "【示範銀行】" + "歡迎預約理專資產健診" * 8 + "拒收請回覆N")
    assert not long["ok"] and any(r["rule_id"] == "SMS_LENGTH" for r in long["results"])
    fund = precheck("edm", "【示範銀行】示範全球投資等級債券基金近一年報酬 8.5%，歡迎洽詢。如不想再收到本行行銷郵件，請點此取消訂閱")
    assert any(r["rule_id"] == "R-MK11" and r["severity"] == "BLOCK" for r in fund["results"])


# ---------------------------------------------------------------- T-HN-101
def test_T_HN_101_submit_to_compliance_and_revision(wired, monkeypatch):
    from app.compliance.store import get_store
    from app.tools import marketing_workbench as mw
    monkeypatch.setattr(mw, "is_mock_mode", lambda: False)   # 真實模式：等 C 核決
    ctx = _ctx()
    camp = _plan_ready(ctx)
    before = len(get_store().cases())
    assert _tool("submit_copy_to_compliance").describe_action({}, ctx)["title"] == "送法遵檢核"
    r = _tool("submit_copy_to_compliance").handler({}, ctx)
    assert len(get_store().cases()) == before + 1
    case = get_store().case(r["case_id"])
    assert case.source_workflow == "marketing_campaign" and case.submitter_dept == "行銷企劃部"
    assert camp.status == "compliance" and mw.compliance_text(camp).startswith("審查中")
    # C 修改後同意：新版本改了 LINE 文案 → D 的文案換成修訂稿
    pages = list(case.current().pages)
    i = next(n for n, p in enumerate(pages) if p.startswith("【LINE】"))
    pages[i] = pages[i] + "（法遵修訂）"
    get_store().add_version(case.case_id, pages, "revise")
    case.opinion.chosen, case.opinion.signed_by, case.status = "conditional", "許主管（虛構）", "signed"
    pub = mw.campaign_public("MK-001")
    assert pub["copies"]["line"]["text"].endswith("（法遵修訂）") and pub["copies"]["line"]["by"] == "compliance"
    assert pub["compliance"]["status"] == "conditional" and pub["status"] == "approval"
    rev = pub["compliance_detail"]["revisions"][0]
    assert rev["channel"] == "line" and rev["after"].endswith("（法遵修訂）") and not rev["before"].endswith("（法遵修訂）")


# ---------------------------------------------------------------- T-HN-102
def test_T_HN_102_dispatch_gate(wired):
    from app.bank.store import BankError
    from app.tools import marketing_workbench as mw
    ctx = _ctx()
    camp = _plan_ready(ctx)
    with pytest.raises(BankError):                       # 主管未核准、法遵未核決
        _tool("dispatch_leads").describe_action({}, ctx)
    _tool("submit_copy_to_compliance").handler({}, ctx)  # mock 模式：修改後同意
    with pytest.raises(BankError):                       # 行銷專員不能核准
        _tool("submit_plan_for_approval").handler({}, ctx)
    with pytest.raises(BankError):                       # 主管還沒核准
        _tool("dispatch_leads").describe_action({}, ctx)
    head = _ctx(role="marketing_head")
    _tool("submit_plan_for_approval").handler({}, head)
    assert _tool("dispatch_leads").describe_action({}, ctx)["title"] == "派發名單給理專"
    with pytest.raises(BankError):
        _tool("dispatch_leads").handler({}, ctx)
    r = _tool("dispatch_leads").handler({}, head)
    cap = int(mw.policy()["max_leads_per_advisor"])
    assert r["task_count"] == sum(r["by_advisor"].values()) == len(mw.ms().tasks()) == camp.funnel.final
    assert all(n <= cap for n in r["by_advisor"].values())


# ---------------------------------------------------------------- T-HN-103
def test_T_HN_103_advisor_tasks_and_opt_out(wired):
    client = wired
    from app.api_marketing import campaign_tags
    from app.tools import marketing_workbench as mw
    ctx = _ctx()
    _plan_ready(ctx)
    _tool("submit_copy_to_compliance").handler({}, ctx)
    head = _ctx(role="marketing_head")
    _tool("submit_plan_for_approval").handler({}, head)
    _tool("dispatch_leads").handler({}, head)
    login_as(client, "A001")
    tasks = client.get("/api/marketing/tasks").json()
    assert tasks and all(t["advisor_id"] == "A001" for t in tasks)
    w006 = next(t for t in tasks if t["customer_id"] == "W006")
    assert w006["tag"] == "年底定存"
    assert campaign_tags(["W006"], "A001")["W006"][0]["tag"] == "年底定存"
    other = next(t for t in mw.ms().tasks() if t.advisor_id != "A001")
    assert client.patch(f"/api/marketing/tasks/{other.task_id}", json={"status": "contacted"}).status_code == 403
    r = client.patch(f"/api/marketing/tasks/{w006['task_id']}", json={"status": "not_needed", "opt_out": True})
    assert r.status_code == 200 and r.json()["opt_out"]
    assert mw.ms().customer("W006")["opt_out"] is True
    from app.marketing.screening import screen_audience
    f = screen_audience(mw.ms(), ["W006"], ["WP-004"], ["advisor"])
    assert f.final == 0 and f.excluded[0].rule_id == "R-MK01"


# ---------------------------------------------------------------- T-HN-104
SEND_PATTERNS = re.compile(r"^\s*(import|from)\s+(smtplib|twilio|linebot|sendgrid|email\.mime)\b|api\.line\.me|notify-api\.line\.me"
                           r"|\.send_message\(|client\(\s*['\"](ses|sns|pinpoint)['\"]", re.M)
D_TOOLS = ("draft_copy.py", "dispatch_leads.py", "submit_copy_to_compliance.py", "build_segment.py", "screen_audience.py",
           "estimate_campaign.py", "get_campaign.py", "suggest_opportunities.py", "submit_plan_for_approval.py",
           "write_plan_section.py")


def test_T_HN_104_no_sending():
    files = [p for p in (REPO / "backend" / "app").rglob("*.py")
             if "marketing" in p.name or p.parent.name == "marketing" or p.name in D_TOOLS]
    assert len(files) >= 18
    offenders = [str(p) for p in files if SEND_PATTERNS.search(p.read_text(encoding="utf-8"))]
    assert not offenders, offenders


# ---------------------------------------------------------------- T-HN-105
def test_T_HN_105_mock_end_to_end(wired, no_network):
    client = wired
    from app.tools import marketing_workbench as mw
    login_as(client, "MK01")
    ev = _run(client)
    assert ev[0]["type"] == "session" and ev[-1] == {"type": "done", "status": "completed"}
    steps = next(e for e in ev if e["type"] == "funnel_updated")["funnel"]["steps"]
    assert sum(1 for s in steps if s["kind"] == "exclude" and s["removed"] > 0) >= 4      # 四層都有剔除
    blocks = [e for e in ev if e["type"] == "copy_checked" and not e["copy"]["passed"]]
    assert len(blocks) >= 2
    assert any(any(r["rule_id"] == "R-CP01" for r in e["copy"]["checks"]) for e in blocks)
    assert any(any(r["rule_id"] == "R-MK10" for r in e["copy"]["checks"]) for e in blocks)
    pub = client.get("/api/marketing/campaigns/MK-001").json()
    assert all(pub["copies"][ch]["passed"] for ch in pub["channels"])
    assert all(p["done"] for p in pub["progress"])
    assert {s["section_id"] for s in pub["plan"]} >= {"background", "audience", "schedule", "risks"}
    assert pub["funnel"]["leads"][0]["advisor_name"] and pub["funnel"]["by_advisor_list"]
    # 三張確認卡依序出現
    order = []
    card = _card(_run(client, "送法遵檢核"))
    order.append(card["tool"])
    ev = events_of(_confirm(client, card["action_id"]))
    assert ev[-1]["status"] == "completed" and "修改後同意" in [e for e in ev if e["type"] == "message"][-1]["text"]
    card = _card(_run(client, "送主管核准"))
    order.append(card["tool"])
    assert _confirm(client, card["action_id"]).status_code == 403          # 行銷專員不能確認
    login_as(client, "MK02")
    assert events_of(_confirm(client, card["action_id"]))[-1]["status"] == "completed"
    card = _card(_run(client, "派發名單"))
    order.append(card["tool"])
    assert events_of(_confirm(client, card["action_id"]))[-1]["status"] == "completed"
    assert order == ["submit_copy_to_compliance", "submit_plan_for_approval", "dispatch_leads"]
    camp = mw.campaign("MK-001")
    assert camp.status == "dispatched" and camp.dispatch["by_advisor"]["A001"] == 40
    login_as(client, "A001")
    tasks = client.get("/api/marketing/tasks").json()
    assert len(tasks) == 40 and any(t["customer_id"] == "W006" for t in tasks)
    from app.api_marketing import advisor_todos, home_posters
    assert advisor_todos({"role": "advisor", "user_id": "A001"})[0]["title"] == "行銷任務：40 位客戶待聯繫"
    posters = home_posters({"role": "marketing_head", "user_id": "MK02"})
    assert set(posters) == {"opportunities", "campaigns_running", "plan_pending"}
    assert posters["opportunities"]["link"].startswith("#/marketing?op=OP-")
    json.dumps(posters, ensure_ascii=False)
