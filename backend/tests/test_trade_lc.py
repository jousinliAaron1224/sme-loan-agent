"""進口開狀（trade-lc，Chris 範圍）：UCP 600 一致性規則、SWIFT 格式、金額大寫、從空白走完、中途問答不改步驟。一律 mock、斷網可跑。"""
import json

import pytest

from app.partner import state
from app.partner.api import router as partner_router
from app.partner.modules import registry
from app.partner.modules.trade_lc import engine, service

DEAL = ["受益人是 VIET WOOD CO., LTD.", "我們是 MORNING WOOD CO., LTD.，統編 12345678", "USD 85,000", "CIF 基隆", "海運"]


@pytest.fixture
def client(client, monkeypatch, tmp_path):
    from app.main import app
    if not any(getattr(r, "path", "").startswith("/api/partner/") for r in app.router.routes):
        app.include_router(partner_router)
    monkeypatch.setenv("BANK_MODE", "auto")
    monkeypatch.setattr(state, "RUNTIME_DIR", tmp_path)
    state.reset()
    yield client
    state.reset()


def say(c, text):
    r = c.post("/api/partner/customer/chat", json={"text": text})
    assert r.status_code == 200, r.text
    return r.json()["state"]


def ev(c, name, status=200, confirm=False, **value):
    r = c.post("/api/partner/customer/event", json={"event": name, "value": value, "confirm": confirm})
    assert r.status_code == status, (name, r.status_code, r.text)
    return r.json().get("state")


def step(s, k):
    return next(x for x in s["steps"] if x["panel_id"] == k)


def to(c, at):
    say(c, "我們要跟越南的供應商進口一批橡膠木板材，對方要求開信用狀。")
    for t in DEAL:
        s = say(c, t)
    if at == "deal":
        return s
    ev(c, "next")
    s = ev(c, "next")
    if at == "terms":
        return s
    for t in ["即期", "最後裝運日 2027-01-31", "有效期限 2027-02-28"]:
        say(c, t)
    s = ev(c, "next")
    if at == "docs":
        return s
    ev(c, "next")
    say(c, "已核有額度")
    return ev(c, "next")


# ---------- 引擎 ----------
def test_presentation_boundary():
    base = {"incoterm": "FOB", "latest_ship": "2027-01-31", "docs": ["invoice"]}
    ok = {c["key"]: c["ok"] for c in engine.check_terms({**base, "expiry": "2027-02-21"})}  # 裝運＋21 天＝效期
    bad = {c["key"]: c["ok"] for c in engine.check_terms({**base, "expiry": "2027-02-20"})}
    assert ok["presentation"] and not bad["presentation"] and bad["ship_expiry"]
    assert not {c["key"]: c["ok"] for c in engine.check_terms({**base, "expiry": "2027-01-30"})}["ship_expiry"]


def test_insurance_rules():
    def ins(inc, docs):
        return next(c for c in engine.check_terms({"incoterm": inc, "docs": docs}) if c["key"] == "insurance")["ok"]
    assert not ins("CIF", ["invoice"]) and ins("CIF", ["invoice", "insurance"])
    assert not ins("FOB", ["insurance"]) and ins("FOB", ["invoice"])


@pytest.mark.parametrize("code,ok", [("DEMOVNV", False), ("DEMOVNVX", True), ("DEMOVNVXXXX", True), ("DEMOVNVXXXXX", False)])
def test_swift(code, ok):
    assert engine.swift_valid(code) is ok


def test_amount_words_tolerance_and_margin():
    assert engine.amount_words("USD", 85000) == "U.S. DOLLARS EIGHTY FIVE THOUSAND ONLY"
    assert engine.amount_words("USD", 1234.5) == "U.S. DOLLARS ONE THOUSAND TWO HUNDRED THIRTY FOUR AND CENTS FIFTY ONLY"
    assert engine.tolerance_range(85000, True) == (76500.0, 93500.0)
    m = engine.margin("USD", 85000)
    assert m["margin"] == 8500 and m["margin_twd"] == round(8500 * engine.policy()["fx_demo"]["USD"])


def test_goods_lookup():
    assert engine.lookup_goods("橡膠木板材")["license"] is False
    assert engine.lookup_goods("醫療器材")["license"] is True


# ---------- 流程 ----------
def test_dispatch():
    assert registry.dispatch("對方要求開信用狀")[0] == "trade-lc"


def test_blank_start_to_submit(client):
    s = say(client, "我們要跟越南的供應商進口一批橡膠木板材，對方要求開信用狀。")
    assert s["module"] == "進口開狀" and "開發信用狀申請準備" in s["chat"][-2]["text"]
    s = to(client, "deal")
    f = {x["key"]: x["value"] for x in step(s, "deal")["components"][0]["data"]["fields"]}
    assert f["beneficiary_name"] == "VIET WOOD CO., LTD." and f["amount"] == 85000 and f["incoterm"] == "CIF"
    state.reset()
    s = to(client, "submit")
    assert s["at"] == "submit" and step(s, "submit")["final_label"] == "確認送出"
    form = client.get("/api/partner/customer/forms/LC-APP").json()
    blob = json.dumps(form, ensure_ascii=False)
    assert "44C 最後裝運日" in blob and "U.S. DOLLARS EIGHTY FIVE THOUSAND ONLY" in blob and "保險單（投保金額 110%）" in blob
    ev(client, "lc_submit", status=409)
    s = ev(client, "lc_submit", confirm=True)
    assert s["stage"] == "submitted" and [n["label"] for n in s["progress"]][:3] == ["申請受理", "條件審核", "額度與保證金確認"]
    assert any(a["action"] == "送出開發信用狀申請" for a in state.get()["audit"])


def test_presentation_shortfall_blocks_terms(client):
    to(client, "terms")
    say(client, "即期")
    say(client, "最後裝運日 2027-01-31")
    s = say(client, "有效期限 2027-02-20")
    items = step(s, "terms")["components"][1]["data"]["items"]
    bad = next(i for i in items if i["title"] == "提示期間與有效期限")
    assert bad["light"] == "yellow" and "20 天，短於提示期間" in bad["text"]
    ev(client, "next", status=400)
    ev(client, "field", key="expiry", value="2027-02-28")
    assert ev(client, "next")["at"] == "docs"


def test_changing_incoterm_marks_docs_stale(client):
    to(client, "submit")
    ev(client, "goto", step="deal")
    s = ev(client, "field", key="incoterm", value="FOB")
    st = {x["panel_id"]: x["status"] for x in s["steps"]}
    assert st["docs"] == "stale"
    s = ev(client, "next")  # 沒受影響的步驟保留，直接跳到要重新確認的「應提示單據」
    assert s["at"] == "docs" and not any(d["on"] for d in step(s, "docs")["components"][0]["data"]["docs"] if d["key"] == "insurance")


@pytest.mark.parametrize("q", ["提示期間是什麼？", "保證金會退嗎？", "什麼是信用狀？", "通知銀行要填什麼？", "即期和遠期差在哪？", "FOB 是什麼？", "分批裝運可以嗎？",
                               "開狀額度是什麼？", "那出口押匯怎麼辦？"])
def test_question_midway_keeps_step_and_values(client, q):
    s = to(client, "terms")
    before = (s["at"], json.dumps(service.m(), ensure_ascii=False), [x["status"] for x in s["steps"]])
    s = say(client, q)
    assert (s["at"], json.dumps(service.m(), ensure_ascii=False), [x["status"] for x in s["steps"]]) == before
    assert s["chat"][-1]["text"] and "請預約行員回電" not in s["chat"][-1]["text"]


def test_new_conversation_clears_and_no_other_data(client):
    to(client, "terms")
    ev(client, "new_chat", confirm=True)
    assert "trade-lc" not in state.get().get("m", {})
    from pathlib import Path
    src = "".join(p.read_text(encoding="utf-8") for p in (Path(__file__).resolve().parents[1] / "app/partner/modules/trade_lc").glob("*.py"))
    assert "credit" not in src and "sme_loan" not in src
