"""T-HN-216～220：個人信貸試算、問答、確認、送件與企業端隔離。"""
import pytest

from app.partner import state
from app.partner.modules.personal_loan import cases, engine, service, session


PERSONAL = "/api/partner/personal-loan"
BUSINESS = "/api/partner/customer"


@pytest.fixture()
def customer(anon_client, monkeypatch, tmp_path):
    monkeypatch.setattr(state, "RUNTIME_DIR", tmp_path)
    monkeypatch.setattr(state, "_state", None)
    return anon_client


def event(client, name, status=200, confirm=False, **value):
    response = client.post(f"{PERSONAL}/event", json={"event": name, "value": value, "confirm": confirm})
    assert response.status_code == status, response.text
    return response.json()


def chat(client, text):
    response = client.post(f"{PERSONAL}/chat", json={"text": text})
    assert response.status_code == 200, response.text
    return response.json()


def confirm(client, card):
    return event(client, card["action"], confirm=True, **card["params"])["state"]


def ready_to_submit(client):
    event(client, "demo")
    plan_view = event(client, "next")["state"]
    scenario, comparison = plan_view["steps"][1]["components"]
    assert scenario["data"]["fields"][0]["value"] is None
    assert all("收入減少" not in "".join(card["conditions"]) for card in comparison["data"]["cards"])
    assert chat(client, "每月少 5,000 元加班收入")["confirm"] is None
    assert service.get()["values"]["income_drop"] == 5000
    event(client, "select", code="adjusted")
    event(client, "next")
    event(client, "next", status=400)
    event(client, "field", key="applicant", value="陳小安（虛構）")
    event(client, "field", key="contact", value="demo@example.invalid")
    event(client, "load", code="PL-INCOME")
    return event(client, "next")["state"]


def test_T_HN_216_scenario_keeps_payment():
    demo = engine.policy()["demo"]
    for plan in engine.compare(demo | {"income": 50000}):
        assert plan["stress"] == plan["baseline"]
    original, adjusted = engine.compare(demo | {"income_drop": 5000})
    assert (original["amount"], adjusted["amount"]) == (180000, 140000)
    assert (original["monthly_payment"], adjusted["monthly_payment"]) == (3479.90, 2706.59)
    assert (original["stress"]["remaining"], adjusted["stress"]["remaining"]) == (6520.10, 7293.41)
    assert not original["stress"]["keeps_buffer"]
    assert adjusted["stress"]["keeps_buffer"]
    for plan in (original, adjusted):
        assert plan["baseline"]["monthly_payment"] == plan["stress"]["monthly_payment"]
        assert plan["total_repayment"] == pytest.approx(plan["monthly_payment"] * 59 + plan["final_payment"])
    original, longer = engine.compare(demo | {"deferred": 0})
    assert longer["monthly_payment"] < original["monthly_payment"]
    assert longer["total_interest"] > original["total_interest"]


def test_T_HN_217_personal_question_and_editable_summary(customer, no_network):
    initial = customer.get(PERSONAL).json()
    assert not initial["started"] and initial["steps"] == []
    assert "居家翻修" in initial["chat"][-1]["options"]
    assert customer.get(f"{PERSONAL}/forms/PL-DRAFT").status_code == 400
    event(customer, "load", status=400, code="PL-INCOME")

    definition = chat(customer, "什麼是生活緩衝？")
    assert definition["confirm"] is None
    assert not definition["state"]["started"]
    assert "至少留下" in definition["state"]["chat"][-1]["text"]

    response = chat(customer, "我想借18萬翻修，其中4萬的工程可以延後")
    assert response["confirm"] is None
    assert service.get()["pending"] is None
    updated = response["state"]
    assert updated["started"]
    assert service.get()["values"]["deferred"] == 40000
    assert updated["chat"][-1]["text"] == service.QUESTIONS["income"]
    fields = {f["key"]: f for f in updated["steps"][0]["components"][0]["data"]["fields"]}
    assert fields["amount"]["value"] == 180000 and fields["amount"]["src"] == "ai"
    help_response = chat(customer, "生活緩衝是什麼？")
    assert help_response["state"]["focus"]["field"] == "buffer"
    assert help_response["confirm"] is None
    assert "至少留下" in help_response["state"]["chat"][-1]["text"]


def test_T_HN_218_edit_invalidates_plan_docs_and_confirmation(customer):
    assert ready_to_submit(customer)["at"] == "submit"
    card = event(customer, "submit", status=409)["confirm"]
    event(customer, "goto", step="basic")
    updated = event(customer, "field", key="income", value=46000)["state"]
    statuses = {step["panel_id"]: step["status"] for step in updated["steps"]}
    assert statuses["plans"] == statuses["docs"] == "stale"
    assert not service.docs_ready()
    event(customer, "submit", status=400, confirm=True, **card["params"])
    event(customer, "field", key="income", value=45000)
    assert service.status("plans") == service.status("docs") == "done"
    event(customer, "submit", status=400, confirm=True, **card["params"])


def test_T_HN_219_retry_and_external_handoff(customer, monkeypatch, no_network):
    ready_to_submit(customer)
    event(customer, "submit", status=400, confirm=True)
    card = event(customer, "submit", status=409)["confirm"]
    assert event(customer, "submit", status=409)["confirm"]["params"] == card["params"]
    sent = confirm(customer, card)
    case_id = sent["case_id"]
    assert sent["progress"][-1]["label"] == "待銀行審查"
    monkeypatch.setattr(session, "_conversation", None)
    assert confirm(customer, card)["case_id"] == case_id
    assert event(customer, "submit")["state"]["case_id"] == case_id
    assert len(cases.read()) == 1
    assert len([a for a in session.get()["audit"] if a["action"] == "確認送出個人信貸模擬申請"]) == 1
    path = f"/api/partner/bank/cases/{case_id}"
    assert customer.get(path).status_code == 400
    monkeypatch.setenv("BANK_MODE", "external")
    monkeypatch.setenv("BANK_TOKEN", "local-test-bank-token")
    assert customer.get(path).status_code == 400
    headers = {"X-Bank-Token": "local-test-bank-token"}
    response = customer.get(path, headers=headers)
    assert response.status_code == 200, response.text
    case = response.json()
    assert case["selected_plan"]["amount"] == 140000
    assert case["selected_plan"]["stress"]["keeps_buffer"]
    assert case["draft"]["case_no"] == case_id
    assert case["attachment_forms"]["PL-INCOME"]["case_no"] == case_id
    assert "confirmation_token" not in case
    assert customer.get("/api/partner/bank/cases/PL-UNKNOWN", headers=headers).status_code == 404
    assert customer.get("/api/partner/bank/case", headers=headers).status_code == 400
    event(customer, "new_chat", confirm=True)
    assert customer.get(path, headers=headers).json() == case
    assert event(customer, "resume", index=0)["state"]["case_id"] == case_id


def test_T_HN_220_personal_and_enterprise_keep_independent_dialogues(customer, no_network):
    business = customer.post(f"{BUSINESS}/chat", json={"text": "我做家具的，年底接了大單，想借500萬買木料"})
    assert business.status_code == 200
    business_view = business.json()["state"]
    assert business_view["module"] == "企業貸款"
    personal_view = event(customer, "demo")["state"]
    assert personal_view["module"] == "個人信貸"
    assert customer.get(BUSINESS).json()["chat"] == business_view["chat"]
    assert customer.get(PERSONAL).json()["chat"] == personal_view["chat"]
    assert customer.post("/api/partner/demo/reset").status_code == 200
    assert not customer.get(BUSINESS).json()["started"]
    assert customer.get(PERSONAL).json()["chat"] == personal_view["chat"]
