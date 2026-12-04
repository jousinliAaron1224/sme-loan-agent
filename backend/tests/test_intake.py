"""後台收件（app/intake，交接 #2 #4 #5）：T-HN-230～236。一律 mock、斷網可跑。"""
import json

import pytest
from conftest import ADMIN_ID, login_as
from test_biz_account import step as biz_step
from test_biz_account import to as biz_to
from test_payroll import to as payroll_to

from app.intake import media, store
from app.partner import progress, state
from app.partner.api import router as partner_router
from app.partner.modules.biz_account import service as biz_service


@pytest.fixture
def client(client, monkeypatch, tmp_path):
    from app.main import app
    if not any(getattr(r, "path", "").startswith("/api/partner/") for r in app.router.routes):
        app.include_router(partner_router)
    monkeypatch.setenv("BANK_MODE", "auto")
    monkeypatch.setattr(state, "RUNTIME_DIR", tmp_path)
    store.reset()
    state.reset()
    yield client
    from app.intake.api import reset
    reset()
    state.reset()


class Later:
    """讓進度軸以為過了很久（auto 節點全部到時間）。"""
    @staticmethod
    def time():
        import time
        return time.time() + 10 ** 6


def payroll_case(c):
    payroll_to(c, "file")
    s = c.post("/api/partner/customer/event", json={"event": "finish", "value": {}, "confirm": True}).json()["state"]
    assert s["stage"] == "submitted"
    rows = c.get("/api/intake/cases").json()
    assert len(rows) == 1 and rows[0]["module"] == "payroll"
    return rows[0]["case_id"]


def partner_dump(c) -> str:
    return json.dumps(c.get("/api/partner/customer").json(), ensure_ascii=False)


def test_submit_creates_case_with_payroll_media_summary(client):
    """T-HN-230：薪資轉帳送出 → 後台一筆案件；節點是銀行端節點；媒體檔解析出筆數、總金額、錯誤筆數。"""
    cid = payroll_case(client)
    d = client.get(f"/api/intake/cases/{cid}").json()
    assert [n["id"] for n in d["nodes"]] == ["onboard", "perm", "first"] and d["current"] == "onboard"
    assert d["payload"]["檢核"]["人數"] == 12 and d["internal"]["媒體檔"]
    assert d["media"]["count"] == 12 and d["media"]["total"] == d["payload"]["檢核"]["每月實發總額"] and d["media"]["error_count"] == 0
    assert d["media"]["trailer_ok"]
    assert all("*" in r["id_no"] or "○" in r["id_no"] or len(r["id_no"]) < 10 for r in d["payload"]["員工名單"])  # 客戶端那份是遮罩過的


def test_media_parse_counts_bad_lines():
    """T-HN-231：媒體檔有壞掉的明細列 → 錯誤筆數與尾錄不符都抓得到。"""
    from app.partner.modules.payroll import engine
    rows = engine.sample_roster()[:3]
    for r in rows:
        r["id_no"] = next(r["id_no"][:9] + str(k) for k in range(10) if engine.id_valid(r["id_no"][:9] + str(k)))
    lines = [b.decode("cp950") for b in engine.media_file("12345678", "123456789012", "1160105", "薪資", rows)]
    ok = media.parse(lines)
    assert ok["count"] == 3 and ok["error_count"] == 0 and ok["trailer_ok"]
    lines[2] = lines[2][:30] + "X" + lines[2][31:]  # 帳號欄位混入非數字
    bad = media.parse(lines)
    assert bad["error_count"] == 1 and not bad["trailer_ok"] and len(bad["errors"]) == 2


def test_advance_in_intake_mode_moves_partner_progress(client, monkeypatch):
    """T-HN-232：後台模式下銀行端節點停住，行員推進後客戶端 /api/partner/* 的進度跟著變；稽核只增。"""
    assert client.put("/api/intake/mode", json={"mode": "intake"}).json()["mode"] == "intake"
    cid = payroll_case(client)
    monkeypatch.setattr(progress, "time", Later)
    st = {n["stage"]: n["status"] for n in client.get("/api/partner/customer").json()["progress"]}
    assert st["build"] == "done" and st["onboard"] == "running" and st["perm"] == "todo"
    before = len(store.AUDIT)
    r = client.post(f"/api/intake/cases/{cid}/advance")
    assert r.status_code == 200 and r.json()["advanced"] == "員工開戶" and r.json()["case"]["current"] == "perm"
    st = {n["stage"]: n["status"] for n in client.get("/api/partner/customer").json()["progress"]}
    assert st["onboard"] == "done" and st["perm"] == "running"
    client.post(f"/api/intake/cases/{cid}/advance")
    client.post(f"/api/intake/cases/{cid}/advance")
    assert client.post(f"/api/intake/cases/{cid}/advance").status_code == 409
    assert all(n["status"] == "done" for n in client.get("/api/partner/customer").json()["progress"])
    assert len(store.AUDIT) > before and any(a["action"] == "完成：員工開戶" for a in client.get(f"/api/intake/cases/{cid}").json()["audit"])


def test_auto_mode_syncs_back_to_intake(client, monkeypatch):
    """T-HN-233：預設 auto 仍逐站通過，後台案件同步成完成。"""
    cid = payroll_case(client)
    monkeypatch.setattr(progress, "time", Later)
    assert all(n["status"] == "done" for n in client.get("/api/partner/customer").json()["progress"])
    assert client.get(f"/api/intake/cases/{cid}").json()["current"] is None


def test_internal_never_in_partner_api(client):
    """T-HN-234：企業開戶的洗錢防制風險評分只在 /api/intake/*，不出現在 /api/partner/*（鐵律 30）。"""
    s = biz_to(client, "book")
    for k, v in (("branch", "中山分行"), ("date", biz_service.slots()["dates"][1]), ("time", "10:00"), ("who", "負責人本人")):
        s = client.post("/api/partner/customer/event", json={"event": "booking", "value": {"key": k, "value": v}}).json()["state"]
    assert biz_step(s, "book")["can_next"]
    client.post("/api/partner/customer/event", json={"event": "book", "value": {}, "confirm": True})
    rows = client.get("/api/intake/cases").json()
    d = client.get(f"/api/intake/cases/{rows[0]['case_id']}").json()
    assert d["module"] == "biz-account" and d["internal"]["洗錢防制風險評分"] in ("low", "medium", "high")
    assert [n["id"] for n in d["nodes"]][:2] == ["sign", "open"]
    dump = partner_dump(client)
    for word in ("洗錢", "風險評分", "婉拒", "intake", rows[0]["case_id"]):
        assert word not in dump


def test_permissions(client, anon_client):
    """T-HN-235：要登入；企業開戶／薪資轉帳只給 rm、admin；企業貸款／進口開狀另給 credit_reviewer；其他角色 403。"""
    cid = payroll_case(client)
    lc = client.post("/api/intake/demo/trade-lc").json()["case_id"]
    assert anon_client.get("/api/intake/cases").status_code == 401
    login_as(anon_client, "A001")
    assert anon_client.get("/api/intake/cases").status_code == 403
    login_as(anon_client, "CR01")
    assert [r["case_id"] for r in anon_client.get("/api/intake/cases").json()] == [lc]
    assert anon_client.get(f"/api/intake/cases/{cid}").status_code == 403
    assert anon_client.post(f"/api/intake/cases/{cid}/advance").status_code == 403
    login_as(anon_client, "RM01")
    assert {r["case_id"] for r in anon_client.get("/api/intake/cases").json()} == {cid, lc}
    assert anon_client.post(f"/api/intake/cases/{cid}/advance").status_code == 200
    login_as(anon_client, ADMIN_ID)


def test_trade_lc_refer_to_credit(client):
    """T-HN-236：進口開狀標「開狀額度屬授信」，轉授信審查後流程 A 的案件清單多一筆；重置後拿掉。"""
    lc = client.post("/api/intake/demo/trade-lc").json()["case_id"]
    d = client.get(f"/api/intake/cases/{lc}").json()
    assert "開狀額度屬授信" in d["credit_note"]
    r = client.post(f"/api/intake/cases/{lc}/refer-credit").json()
    ids = [c["case_id"] for c in client.get("/api/credit/cases").json()]
    assert r["credit_case_id"] in ids
    assert client.post(f"/api/intake/cases/{lc}/refer-credit").json()["credit_case_id"] == r["credit_case_id"]  # 不重複加
    assert client.post("/api/reset").status_code == 200
    assert r["credit_case_id"] not in [c["case_id"] for c in client.get("/api/credit/cases").json()]
