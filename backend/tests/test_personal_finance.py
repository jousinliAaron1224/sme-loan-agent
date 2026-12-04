"""T-HN-221～225：共用帳本、收支健檢及個人信貸銜接。"""
import pytest

from app.partner import state
from app.partner.modules.personal_loan import cases, engine, service


FINANCE = "/api/partner/personal-finance"
LOAN = "/api/partner/personal-loan"
GOAL = {"target": 30000, "saved": 0, "months": 10}
PLAN = {"include_one_off": False, "goal": GOAL, "reductions": {}}
VIDEO = "subscription:ACC-P001-01/video"
CLOUD = "subscription:ACC-P001-01/cloud"
DEMO_CUTS = {VIDEO: 400, CLOUD: 300, "group:外送": 1300}


@pytest.fixture()
def customer(anon_client, monkeypatch, tmp_path):
    monkeypatch.setattr(state, "RUNTIME_DIR", tmp_path)
    return anon_client


def read(client, page, **scope):
    response = client.get(f"{FINANCE}/{page}", params=scope)
    assert response.status_code == 200, response.text
    return response.json()


def save(client, scope, plan):
    response = client.post(f"{FINANCE}/checkup", json={"scope": scope, "plan": plan})
    assert response.status_code == 200, response.text
    return response.json()


def event(client, name, status=200, confirm=False, **value):
    response = client.post(f"{LOAN}/event", json={"event": name, "value": value, "confirm": confirm})
    assert response.status_code == status, response.text
    return response.json()


def test_T_HN_221_ledger_groups_and_spending_exclusions(customer):
    book = read(customer, "ledger")
    assert book["as_of"] == "2026-11-15"
    assert {a["last_four"] for a in book["accounts"]} == {"0301", "0302"}
    assert all(a["as_of"] == book["as_of"] and a["balance"] > 0 for a in book["accounts"])
    rows = {t["txn_id"]: t for day in book["days"] for t in day["transactions"]}
    assert rows["2026-11-ticket"]["spending"] == 1500
    assert rows["2026-11-ticket-payment"]["spending"] == 0
    assert rows["2026-11-ticket-payment"]["excluded"] == "已計入刷卡明細"
    assert rows["2026-11-transfer-out"]["spending"] == rows["2026-11-transfer-in"]["spending"] == 0
    assert book["totals"]["income"] == 50000
    assert book["totals"]["spending"] == sum(d["spending"] for d in book["days"]) == 31300
    assert sum(c["amount"] for c in book["categories"]) == 31300
    subs = {s["name"]: s for s in book["recurring"] if s["subscription"]}
    assert set(subs) == {"電信", "AI 工具", "影音", "雲端"}
    assert sum(s["monthly_amount"] for s in subs.values()) == book["subscription_monthly"] == 2000
    assert subs["影音"]["last_date"] == "2026-10-23" and len(subs["影音"]["transactions"]) == 2
    assert book["fixed_monthly"] == 27000


def test_T_HN_222_mock_review_requires_confirmation_and_updates_both_views(customer, no_network):
    scope = {"account_id": "ACC-P001-02", "start": "2026-11-10", "end": "2026-11-15"}
    book = read(customer, "ledger", **scope, category="待分類")
    assert book["scope"] == scope
    row, = book["days"][0]["transactions"]
    txn_id = row["txn_id"]
    assert row["category"] == "待分類" and row["spending"] == 800
    response = customer.post(f"{FINANCE}/review", json={"scope": scope, "page": "ledger"})
    assert response.status_code == 200, response.text
    review = response.json()
    assert review["suggestions"] == [{"txn_id": txn_id, "category": "生活必需品", "question": "「行動支付代收 生活市集」是否屬於生活必需品？"}]
    assert {r["name"] for r in review["possible"]} == {"生活市集"}

    suggestion = {"txn_id": txn_id, "category": "生活必需品"}
    assert customer.post(f"{FINANCE}/classify", json=suggestion).status_code == 400
    before = read(customer, "checkup", **scope)
    assert before["scope"] == scope
    assert any(c == {"name": "待分類", "amount": 800} for c in before["categories"])
    assert customer.post(f"{FINANCE}/classify", json={**suggestion, "confirm": True}).status_code == 200
    assert read(customer, "ledger", **scope, category="待分類")["days"] == []
    after = read(customer, "ledger", **scope, category="生活必需品")
    assert after["days"][0]["transactions"][0]["category"] == "生活必需品"
    assert after["totals"] == book["totals"]
    report = read(customer, "checkup", **scope)
    assert report["categories"] == after["categories"]
    assert {"name": "生活必需品", "amount": 800} in report["categories"]
    assert report["forecast"]["spending"] == before["forecast"]["spending"]


def test_T_HN_223_demo_forecast_and_goal(customer, no_network):
    initial = read(customer, "checkup")
    forecast = initial["forecast"]
    assert (forecast["income"], forecast["incurred"], forecast["unpaid_fixed"], forecast["remaining_variable"]) == (50000, 31300, 5700, 10000)
    assert (forecast["spending"], forecast["net"]) == (47000, 3000)
    assert {item["name"] for item in forecast["unpaid"]} == {"既有貸款", "影音", "雲端"}
    assert set(DEMO_CUTS) <= {o["id"] for o in initial["options"]}
    report = save(customer, initial["scope"], PLAN | {"reductions": DEMO_CUTS})
    assert (report["savings"]["amount"], report["savings"]["net"]) == (2000, 5000)
    assert [(g["months"], g["eta"], g["required_monthly"], g["monthly_gap"]) for g in report["goals"].values()] == [
        (10, "2027-09-15", 3000, 0), (6, "2027-05-15", 3000, 0),
    ]
    explanation = customer.post(f"{FINANCE}/review", json={"scope": report["scope"], "page": "checkup"})
    assert "10 個月" in explanation.json()["text"] and "6 個月" in explanation.json()["text"]
    assert read(customer, "checkup")["plan"]["reductions"] == DEMO_CUTS


def test_T_HN_224_one_off_stays_in_history_and_overlapping_cuts_count_once(customer):
    scope = read(customer, "checkup", start="2026-09-01")["scope"]
    historic = save(customer, scope, PLAN)
    with_repair = save(customer, scope, PLAN | {"include_one_off": True})
    assert [t["txn_id"] for t in historic["one_off_transactions"]] == ["2026-09-repair"]
    assert historic["categories"] == with_repair["categories"]
    assert historic["actual"] == with_repair["actual"]
    assert with_repair["forecast"]["incurred"] == historic["forecast"]["incurred"]
    assert with_repair["forecast"]["daily_spending"] == historic["forecast"]["daily_spending"] + 1200
    assert with_repair["forecast"]["remaining_variable"] > historic["forecast"]["remaining_variable"]
    default_scope = read(customer, "checkup")["scope"]
    overlap = save(customer, default_scope, PLAN | {"reductions": {VIDEO: 400, "category:娛樂": 3400}})
    cuts = {cut["id"]: cut["applied"] for cut in overlap["savings"]["applied"]}
    assert cuts == {VIDEO: 400, "category:娛樂": 3000}
    assert overlap["savings"]["amount"] == 3400


def test_T_HN_225_loan_import_confirm_and_use_actual_for_draft(customer):
    init = read(customer, "checkup")
    report = save(customer, init["scope"], PLAN | {"reductions": DEMO_CUTS})
    actual = report["actual"]
    assert actual["scope"] == {"account_id": "", "start": "2026-10-01", "end": "2026-10-31"}
    assert (actual["income"], actual["living"], actual["debt"], actual["net"]) == (50000, 42000, 5000, 3000)
    card = event(customer, "import_budget", scope=report["scope"], status=409)["confirm"]
    assert any("2026-10-01 至 2026-10-31" in line for line in card["lines"])
    assert not customer.get(LOAN).json()["started"]
    event(customer, "import_budget", token="unknown", confirm=True, status=400)
    imported = event(customer, "import_budget", confirm=True, **card["params"])["state"]
    assert imported["budget_source"]["scope"] == actual["scope"]
    assert imported["budget_source"]["source"] == actual["source"]
    event(customer, "demo")
    assert service.get()["values"].get("expenses") == 42000
    current = event(customer, "next")["state"]
    cards = next(c for c in current["steps"][1]["components"] if c["type"] == "product_cards")["data"]["cards"]
    plan = next(c for c in cards if c["code"] == "adjusted")
    baseline, reduced = plan["cashflow"]["scenarios"]
    payment = engine.amortize(140000, 60, 0.06)["monthly_payment"]
    assert (baseline["before"], reduced["before"]) == (3000, 5000)
    assert baseline["after"]["monthly_payment"] == reduced["after"]["monthly_payment"] == payment == 2706.59
    assert baseline["after"]["remaining"] == 293.41 and reduced["after"]["remaining"] == 2293.41
    assert (baseline["goal_before"]["months"], reduced["goal_before"]["months"]) == (10, 6)
    assert (baseline["goal_after"]["months"], reduced["goal_after"]["months"]) == (65, 14)

    event(customer, "select", code="adjusted")
    event(customer, "next")
    draft = customer.get(f"{LOAN}/forms/PL-DRAFT").json()["form"]
    rows = dict(draft["blocks"][1]["rows"])
    assert rows[engine.LABELS["expenses"]] == "4.2 萬元"
    assert rows[engine.LABELS["existing"]] == "0.5 萬元"
    event(customer, "field", key="applicant", value="陳小安（虛構）")
    event(customer, "field", key="contact", value="demo@example.invalid")
    event(customer, "load", code="PL-INCOME")
    event(customer, "next")
    submit = event(customer, "submit", status=409)["confirm"]
    receipt = event(customer, "submit", confirm=True, **submit["params"])["state"]
    package = cases.read()[receipt["case_id"]]
    assert package["application"]["expenses"] == 42000
    assert package["selected_plan"]["baseline"]["remaining"] == 293.41
