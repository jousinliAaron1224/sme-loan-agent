"""企業開戶（biz-account，Chris 範圍）：引擎、從空白走完、中途問答不改步驟、客戶端不出現內部用語。一律 mock、斷網可跑。"""
import json
import re
from pathlib import Path

import pytest

from app.partner import state
from app.partner.api import router as partner_router
from app.partner.modules.biz_account import engine, service

ROOT = Path(__file__).resolve().parents[2]
BANNED = re.compile("洗錢|制裁|可疑|風險等級|高風險|一定可以|保證開戶")
COMPANY = ["00000000", "晨曦木藝有限公司", "代表人是王小明", "資本額 500 萬元，2022 年 3 月設立",
           "台北市中山區南京東路一段 1 號，營業處所相同", "董事王小明、監察人陳大華", "木製家具設計與製造"]
PURPOSE = ["營業收付", "每月往來約 300 萬", "營業收入", "無", "沒有", "否", "否", "臺灣"]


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
    s = say(c, "我們公司想在華南開一個公司戶。")
    for t in COMPANY:
        s = say(c, t)
    if at == "company":
        return s
    ev(c, "consent")
    ev(c, "next")
    say(c, "王小明 70%、陳大華 30%")
    s = ev(c, "next")
    if at == "purpose":
        return s
    for t in PURPOSE:
        s = say(c, t)
    s = ev(c, "next")
    if at == "docs":
        return s
    for i in step(s, "docs")["components"][0]["data"]["items"]:
        ev(c, "load", code=i["code"])
    ev(c, "next")
    ev(c, "field", key="account", value="活期存款")
    ev(c, "field", key="ebank", value="申請")
    return ev(c, "next")


# ---------- 引擎 ----------
def test_ubo_threshold_is_strictly_over_25():
    r = engine.identify_ubo([{"name": "甲", "pct": 25.0}, {"name": "乙", "pct": 25.1}, {"name": "丙", "pct": 49.9}], ["丁"])
    assert r["method"] == "ownership" and [o["name"] for o in r["owners"]] == ["丙", "乙"]


def test_ubo_falls_back_to_senior_management_and_exempt():
    r = engine.identify_ubo([{"name": f"股東{i}", "pct": 20} for i in range(5)], ["王小明", "陳大華"])
    assert r == {"method": "senior_management", "owners": [{"name": "王小明", "pct": None}, {"name": "陳大華", "pct": None}]}
    assert engine.identify_ubo([{"name": "甲", "pct": 90}], [], exempt=True)["method"] == "exempt"


def test_ubo_indirect_one_layer():
    r = engine.identify_ubo([{"name": "某投資有限公司", "pct": 60, "natural": False, "holders": [{"name": "甲", "pct": 50}]}, {"name": "乙", "pct": 40}], [])
    assert {o["name"]: o["pct"] for o in r["owners"]} == {"甲": 30.0, "乙": 40.0}


def test_document_checklist_rules():
    u = {"owners": [{"name": "王小明", "pct": 70}]}
    base = engine.document_checklist("有限公司", u, "王小明")
    assert "BA02" in base and "BA03" not in base and "BA05" not in base and "BA11" not in base
    assert {"BA11", "BA12"} <= set(engine.document_checklist("有限公司", u, "王小明", agent=True))
    assert "BA13" in engine.document_checklist("有限公司", u, "王小明", risk="high")
    assert "BA03" in engine.document_checklist("股份有限公司", u, "王小明")
    assert {"BA08", "BA09", "BA10"} <= set(engine.document_checklist("合夥", u, "王小明"))
    assert "BA05" in engine.document_checklist("有限公司", {"owners": [{"name": "陳大華", "pct": 70}]}, "王小明")


def test_internal_score():
    assert engine.aml_risk({"offshore": "無", "pep": "否", "cash": "無"}, 5_000_000, 30) == "low"
    assert engine.aml_risk({"offshore": "有", "pep": "是"}, 5_000_000, 30) == "high"


# ---------- 從空白走完 ----------
def test_blank_start_and_full_flow(client, monkeypatch):
    s = say(client, "我們公司想在華南開一個公司戶。")
    assert s["module"] == "企業開戶" and [x["status"] for x in s["steps"]][:2] == ["current", "locked"]
    assert "協助貴公司完成開戶準備" in s["chat"][-2]["text"] and s["chat"][-1]["text"] == service.QUESTION["tax_id"]
    assert all(f["value"] is None for f in step(s, "company")["components"][0]["data"]["fields"])
    s = to(client, "company")
    f = {x["key"]: x for x in step(s, "company")["components"][0]["data"]["fields"]}
    assert f["rep"]["value"] == "王小明" and f["rep"]["src"] == "ai" and f["capital"]["value"] == 5_000_000 and f["office"]["value"] == f["address"]["value"]
    ev(client, "next", status=400)  # 還沒同意蒐集個資
    s = to(client, "book")
    assert s["at"] == "book" and step(s, "book")["final_label"] == "確認預約" and not step(s, "book")["can_next"]
    for k, v in (("branch", "中山分行"), ("date", service.slots()["dates"][1]), ("time", "10:00"), ("who", "負責人本人")):
        s = ev(client, "booking", key=k, value=v)
    assert step(s, "book")["can_next"]
    assert ev(client, "book", status=409) is None and state.get()["stage"] != "submitted"
    s = ev(client, "book", confirm=True)
    assert s["stage"] == "submitted" and s["chat"][-1]["text"].startswith("已預約 12 月 8 日 10:00 中山分行辦理開戶")
    assert [n["label"] for n in s["progress"]][:3] == ["預約受理", "資料預審", "臨櫃面簽與身分核驗"]
    assert any(a["action"] == "確認預約臨櫃面簽" for a in state.get()["audit"])
    form = client.get("/api/partner/customer/forms/BA-APP").json()
    assert "70.0%" in json.dumps(form, ensure_ascii=False) and form["form"]["title"] == "開戶申請書"


def test_ubo_result_and_percentage_is_linked(client):
    s = to(client, "purpose")
    assert s["chat"][-1]["text"].startswith("已確認實質受益人 2 位：王小明，持股 ⟦70.0%|ba.h.0⟧")
    assert s["chat"][-1]["facts"]["ba.h.0"]["evidence"]
    assert step(s, "ubo")["summary"] == "實質受益人 2 位"


def test_agent_adds_documents_and_marks_docs_stale(client):
    s = to(client, "book")
    s = ev(client, "booking", key="who", value="代理人")
    assert s["at"] == "docs" and step(s, "book")["status"] == "locked"  # 文件清單變了，先回到應備文件重新確認
    ev(client, "book", status=400, confirm=True)
    codes = [i["code"] for i in step(s, "docs")["components"][0]["data"]["items"]]
    assert {"BA11", "BA12"} <= set(codes)


def test_changing_company_marks_later_steps_stale(client):
    to(client, "book")
    ev(client, "goto", step="company")
    s = ev(client, "field", key="org", value="股份有限公司")
    st = {x["panel_id"]: x["status"] for x in s["steps"]}
    assert st["company"] == "current" and st["ubo"] == "done" and st["docs"] == "stale" and st["book"] == "locked"


@pytest.mark.parametrize("q", ["什麼是實質受益人？", "印鑑是什麼？", "需要本人到場嗎？", "開戶要多久？", "可以線上開戶嗎？", "要準備什麼文件？",
                               "統一編號是什麼？", "開戶要費用嗎？", "企業網路銀行是什麼？"])
def test_question_midway_keeps_step_and_values(client, q):
    s = to(client, "purpose")
    before = (s["at"], json.dumps(service.m(), ensure_ascii=False), [x["status"] for x in s["steps"]])
    s = say(client, q)
    assert (s["at"], json.dumps(service.m(), ensure_ascii=False), [x["status"] for x in s["steps"]]) == before
    assert s["chat"][-1]["text"] and not s["chat"][-1].get("step")


def test_new_conversation_clears_module(client):
    to(client, "docs")
    ev(client, "new_chat", confirm=True)
    assert "biz-account" not in state.get().get("m", {})
    s = say(client, "想開公司帳戶")
    assert all(f["value"] is None for f in step(s, "company")["components"][0]["data"]["fields"])


def test_no_internal_words_anywhere(client, monkeypatch):
    monkeypatch.setattr(service, "_risk", lambda: "high")  # 內部計分為高時，客戶端也只看到文件名稱
    s = to(client, "book")
    blob = json.dumps(s, ensure_ascii=False) + json.dumps(client.get("/api/partner/customer/forms/BA-APP").json(), ensure_ascii=False)
    for code in engine.documents():
        blob += json.dumps(client.get(f"/api/partner/documents/{code}").json(), ensure_ascii=False)
    assert "資金來源說明" in blob and not BANNED.search(blob)
    faq = (ROOT / "data/partner/biz-account/faq.json").read_text(encoding="utf-8")
    assert not BANNED.search(faq)


def test_module_reads_no_other_customer_data():
    src = "".join(p.read_text(encoding="utf-8") for p in (ROOT / "backend/app/partner/modules/biz_account").glob("*.py"))
    assert "credit" not in src and "sme_loan" not in src and "B010" not in src


def test_loan_still_dispatches_first():
    from app.partner.modules import registry
    assert registry.dispatch("想借 500 萬買木料")[0] == "sme-loan"
    assert registry.dispatch("我們公司想開一個公司戶")[0] == "biz-account"


def test_founded_date_picker_and_text():
    """設立日期：日曆選單送 ISO；對話的「2019 年 3 月」、民國年也收；不得晚於今日。"""
    from app.partner.modules.biz_account import service as ba
    assert ba.to_date("2019-03-15") == "2019-03-15"
    assert ba.to_date("2019 年 3 月") == "2019-03-01"
    assert ba.to_date("民國 108 年 3 月 15 日") == "2019-03-15"
    assert ba.to_date("234") is None and ba.to_date("2019-02-30") is None
