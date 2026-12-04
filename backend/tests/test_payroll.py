"""薪資轉帳（payroll，Chris 範圍）：名單檢核、媒體檔、遮罩、從空白走完、中途問答不改步驟。一律 mock、斷網可跑。"""
import json
import re

import pytest

from app.partner import state
from app.partner.api import router as partner_router
from app.partner.modules import registry
from app.partner.modules.payroll import engine, service

ACCOUNT = ["已在本行開戶", "帳號 123456789012", "統編 12345678", "每月 5 日撥薪，遇假日提前", "每月薪資總額約 54 萬", "公司負擔"]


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


def good_id(prefix9: str) -> str:
    return next(prefix9 + str(d) for d in range(10) if engine.id_valid(prefix9 + str(d)))


def fix_all(c):
    rows = engine.sample_roster()
    ev(c, "roster_fix", no=7, key="id_no", value=good_id(rows[6]["id_no"][:9]))
    ev(c, "roster_fix", no=11, key="account", value="12345678901234")
    return ev(c, "roster_fix", no=12, key="amount", value=45000)


def to(c, at):
    say(c, "我們公司想開辦薪資轉帳，員工有 12 個人。")
    for t in ACCOUNT:
        s = say(c, t)
    if at == "account":
        return s
    ev(c, "next")
    ev(c, "roster_upload")
    s = ev(c, "next")
    if at == "check":
        return s
    fix_all(c)
    ev(c, "next")
    ev(c, "field", key="onboard", value="員工自行線上開戶")
    ev(c, "next")
    say(c, "經辦是林小美，放行主管是王小明")
    ev(c, "next", status=409)
    return ev(c, "next", confirm=True)


# ---------- 引擎 ----------
def test_id_checksum():
    assert engine.id_valid("A123456789") and not engine.id_valid("A123456788") and not engine.id_valid("A323456789")
    assert engine.id_valid(good_id("A80000001"))  # 新式居留證號（第 2 碼 8）


def test_sample_roster_has_exactly_three_errors():
    c = engine.check_roster(engine.sample_roster())
    assert {(i["title"], tuple(i["rows"])) for i in c["issues"]} == {("身分證字號格式", (7,)), ("帳號重複", (9, 11)), ("金額異常", (12,))}
    assert c["count"] == 12 and c["own"] == 8 and c["other"] == 4


def test_media_file_fixed_length_and_trailer():
    rows = engine.sample_roster()
    with pytest.raises(ValueError):
        engine.media_file("12345678", "123456789012", "1160105", "薪資", rows)  # 錯誤名單不產生檔案
    rows[6]["id_no"] = good_id(rows[6]["id_no"][:9])
    rows[10]["account"] = "12345678901234"
    rows[11]["amount"] = 45000
    lines = engine.media_file("12345678", "123456789012", "1160105", "薪資", rows)
    assert {len(x) for x in lines} == {engine.media_format()["length"]} and len(lines) == 14
    t = lines[-1].decode("cp950")
    assert t.startswith("T") and int(t[1:7]) == 12 and int(t[7:22]) == sum(r["amount"] for r in rows) == 540000


def test_masking():
    assert engine.mask_id("A123456789") == "A12****789" and engine.mask_account("123456789012") == "****9012" and engine.mask_name("王建明") == "王○明"


# ---------- 流程 ----------
def test_dispatch_payroll_vs_loan():
    assert registry.dispatch("我們公司想開辦薪資轉帳")[0] == "payroll"
    assert registry.dispatch("下個月要發薪，想借 100 萬週轉")[0] == "sme-loan"


def test_blank_start_to_submit(client):
    s = say(client, "我們公司想開辦薪資轉帳，員工有 12 個人。")
    assert s["module"] == "薪資轉帳" and s["chat"][-1]["text"] == service.QUESTION["has_account"]
    f = {x["key"]: x for x in step(s, "account")["components"][0]["data"]["fields"]}
    assert f["headcount"]["value"] == 12 and f["pay_day"]["value"] is None
    s = to(client, "check")
    d = step(s, "check")["components"][0]["data"]
    assert [i["title"] for i in d["issues"]] == ["身分證字號格式", "金額異常", "帳號重複", "其餘 8 列"]
    ev(client, "next", status=400)
    s = fix_all(client)
    assert step(s, "check")["components"][0]["data"]["issues"][0]["title"] == "12 列全部正常"
    state.reset()
    s = to(client, "file")
    assert s["at"] == "file" and step(s, "file")["final_label"] == "送出開辦申請"
    assert any(a["action"] == "確認薪資轉帳約定書" for a in state.get()["audit"])
    pf = step(s, "file")["components"][0]["data"]
    assert pf["ok"] and "54.0 萬元" in json.dumps(pf["rows"], ensure_ascii=False)
    r = client.get("/api/partner/payroll/media")
    assert r.status_code == 200 and len(r.content.split(b"\r\n")) == 15
    ev(client, "finish", status=409)
    s = ev(client, "finish", confirm=True)
    assert s["stage"] == "submitted" and [n["label"] for n in s["progress"]][:3] == ["約定書受理", "名單建檔", "員工開戶"]


def test_api_never_shows_full_employee_ids_or_accounts(client):
    s = to(client, "file")
    blob = json.dumps(s, ensure_ascii=False) + json.dumps(client.get("/api/partner/customer/forms/PR-CON").json(), ensure_ascii=False)
    for r in engine.sample_roster():
        assert r["id_no"] not in blob and r["account"] not in blob
    assert "A12" not in blob or "****" in blob


def test_fixing_roster_keeps_upload_step_done(client):
    s = to(client, "check")
    s = fix_all(client)
    st = {x["panel_id"]: x["status"] for x in s["steps"]}
    assert st["roster"] == "done" and st["check"] == "current"


@pytest.mark.parametrize("q", ["媒體檔是什麼？", "放行是什麼意思？", "跨行入帳誰付費？", "員工一定要開華南帳戶嗎？", "摘要是什麼？", "什麼時候要存足款項？",
                               "名單要什麼格式？", "撥薪日遇到假日怎麼辦？"])
def test_question_midway_keeps_step_and_values(client, q):
    s = to(client, "check")
    before = (s["at"], json.dumps(service.m(), ensure_ascii=False), [x["status"] for x in s["steps"]])
    s = say(client, q)
    assert (s["at"], json.dumps(service.m(), ensure_ascii=False), [x["status"] for x in s["steps"]]) == before
    assert s["chat"][-1]["text"] and "請預約行員回電" not in s["chat"][-1]["text"]


def test_no_account_blocks_and_new_conversation_clears(client):
    say(client, "想辦代發薪資")
    s = say(client, "還沒開戶")
    assert "請先辦理企業開戶" in s["chat"][-1]["text"]
    ev(client, "next", status=400)
    ev(client, "new_chat", confirm=True)
    assert "payroll" not in state.get().get("m", {})


def test_module_reads_no_other_customer_data():
    from pathlib import Path
    src = "".join(p.read_text(encoding="utf-8") for p in (Path(__file__).resolve().parents[1] / "app/partner/modules/payroll").glob("*.py"))
    assert "credit" not in src and "sme_loan" not in src and re.search(r"B0\d\d", src) is None
