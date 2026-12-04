"""客戶端（app.partner，F-213）客戶流程與 API：照抄組員 sme-loan-agent 的 backend/tests/test_flow.py（來源見 data/partner/SOURCE.md），
改 import（app.x → app.partner.x）與路徑（/api/x → /api/partner/x、data/ → data/partner/）。一律 mock、斷網可跑。
"""
import json
import re
from pathlib import Path

import pytest

from app.partner import panels, state
from app.partner.engine import store
from app.partner.evidence import MARK, Facts, manifest, plain, used
from app.partner.llm import guard
from app.partner.modules import registry
from app.partner.modules.sme_loan import facts as fx
from app.partner.modules.sme_loan import flow, service

from app.partner import progress as partner_progress
from app.partner.api import router as partner_router


class Clock:
    """把進度軸的時間往前撥。"""
    def __init__(self):
        self.skip = 0.0

    def time(self):
        import time
        return time.time() + self.skip


@pytest.fixture
def clock(monkeypatch):
    c = Clock()
    monkeypatch.setattr(partner_progress, "time", c)
    return c


@pytest.fixture
def client(client, monkeypatch, tmp_path):
    """conftest 的 client（已登入）＋客戶端狀態寫到暫存資料夾、每個測試從 demo 初始狀態開始。
    主程式還沒掛 /api/partner（子代理 worktree）時先補掛，掛過就不重複。"""
    from app.main import app
    if not any(getattr(r, "path", "").startswith("/api/partner/") for r in app.router.routes):
        app.include_router(partner_router)
    monkeypatch.setenv("BANK_MODE", "auto")
    monkeypatch.setattr(state, "RUNTIME_DIR", tmp_path)
    state.reset()
    yield client
    state.reset()


ROOT = Path(__file__).resolve().parents[2]
UPLOADS = ["D02", "D03", "D04", "D05", "D10"]
FIRST = "我做家具的，公司成立5年，年底接了大單，想借500萬買木料"


def ev(c, name, status=200, confirm=False, **value):
    r = c.post("/api/partner/customer/event", json={"event": name, "value": value, "confirm": confirm})
    assert r.status_code == status, (name, r.status_code, r.text)
    return r.json()


def say(c, text):
    r = c.post("/api/partner/customer/chat", json={"text": text})
    assert r.status_code == 200, r.text
    return r.json()


def last(c):
    return plain(c.get("/api/partner/customer").json()["chat"][-1]["text"])


def panel(s, pid):
    return next(p for p in s["steps"] + s["panels"] if p["panel_id"] == pid and p["components"])


def status(s):
    return {x["panel_id"]: x["status"] for x in s["steps"]}


def to_plans(c):
    say(c, FIRST)
    say(c, "沒有擔保品")
    return ev(c, "next")["state"]


def to_terms(c):
    to_plans(c)
    ev(c, "select", code="SME-01")
    return ev(c, "next")["state"]


def to_health(c, d05=True):
    to_terms(c)
    ev(c, "next")
    for d in UPLOADS + ["D01", "D07", "D09"] + (["D05"] if d05 else []):
        ev(c, "load", code=d)
    return ev(c, "next")["state"]


def handle_issues(c):
    """初步徵信評估：每個待確認項目上傳待補文件（全部處理完才能按下一步）。"""
    from app.partner.modules.sme_loan import service
    for k in service.pending_issues():
        ev(c, "load_extra", key=k)


def to_submitted(c, amount=3_800_000, d05=True):
    to_health(c, d05)
    ev(c, "consent")
    handle_issues(c)
    ev(c, "next")
    if amount != 5_000_000:
        ev(c, "goto", step="terms")
        ev(c, "terms", amount=amount)
        ev(c, "next")
        for d in ("D01", "D09"):
            ev(c, "load", code=d)
        ev(c, "next")
        handle_issues(c)
        ev(c, "next")
    return ev(c, "submit", confirm=True)["state"]


def axis(c):
    return {n["stage"]: n for n in c.get("/api/partner/customer").json()["progress"]}


# ---------- F-42 ----------
def test_before_first_message_only_chat(client):
    s = client.get("/api/partner/customer").json()
    assert not s["started"] and s["panels"] == [] and s["steps"] == [] and s["progress"] == []


def test_first_message_grows_panel_with_prefill(client):
    s = say(client, FIRST)["state"]
    assert s["started"] and s["module"] == "企業貸款"
    f = {x["key"]: x for x in panel(s, "basic")["components"][0]["data"]["fields"]}
    assert list(f) == ["amount", "purpose", "industry", "years", "collateral"]
    assert f["purpose"]["value"] == "working_capital" and f["purpose"]["kind"] == "select"
    assert {"label": "其他", "value": "other"} in f["purpose"]["options"]
    assert f["amount"]["value"] == 5_000_000 and f["amount"]["src"] == "ai"
    assert f["years"]["value"] == 5 and f["collateral"]["value"] is None
    ev(client, "next", status=400)  # 還有一格沒填


def test_purpose_select_other_needs_note(client):
    """工作頁資金用途選「其他」：要附用途說明才收，存成 purpose_note。"""
    say(client, FIRST)
    ev(client, "field", status=400, key="purpose", value="other")
    s = ev(client, "field", key="purpose", value="other", note="償還供應商貨款")["state"]
    f = {x["key"]: x for x in panel(s, "basic")["components"][0]["data"]["fields"]}
    assert f["purpose"]["value"] == "other" and f["purpose"]["note"] == "償還供應商貨款"
    ev(client, "field", key="purpose", value="working_capital")
    assert "purpose_note" not in state.get()["answers"]


def test_out_of_scope_goes_to_human(client):
    s = say(client, "我想買基金")["state"]
    assert not s["started"] and "預約行員回電" in s["chat"][-1]["text"]
    assert registry.dispatch("想借錢買機器")[0] == "sme-loan" and registry.dispatch("辦信用卡") == (None, True)


def test_focus_field(client):
    say(client, FIRST)
    r = say(client, "擔保品是什麼？")["state"]
    assert r["focus"] == {"panel": "basic", "component": "basic", "field": "collateral"}
    to = {a["key"] for a in panel(r, "basic")["components"][0]["data"]["fields"] if a["value"] is not None}
    assert "collateral" not in to  # 問問題不會被當成回答


def test_no_collateral_question_explains_sme_guarantee(client):
    """問「沒有房子可以抵押還能借嗎」：說明信保方案、對話繼續，不回「查無相關資料／預約回電」；無擔保品也有方案可選。"""
    say(client, FIRST)
    r = say(client, "沒有房子可以抵押，這樣還能借嗎？")["state"]
    t = last(client)
    assert "信保" in t and "查無相關資料" not in t and "回電" not in t, t
    assert r["focus"] == {"panel": "basic", "component": "basic", "field": "collateral"}
    from app.partner.engine import products, store
    prof = {"purpose": "working_capital", "amount": 3_000_000, "years": 8, "has_collateral": False,
            "employees": 20, "is_sme": True, "tenor_months": 36}
    plans = products.match(store.products(), prof)
    assert plans and any(p["guarantee_required"] for p in plans), "無擔保品應有信保方案可申請"


def test_edits_never_add_chat_only_next_does(client):
    to_terms(client)
    n = len(state.get()["chat"])
    for i in range(10):
        ev(client, "terms", amount=3_000_000 + i * 100_000, months=24)
    assert len(state.get()["chat"]) == n
    ev(client, "next")
    assert len(state.get()["chat"]) == n + 1
    assert re.search(r"已確認申請金額 390 萬元、借款期間 24 個月，月付金約 [\d.]+～[\d.]+ 萬元。請確認應備文件。", last(client))
    ev(client, "load", code="D04")
    ev(client, "load", code="D10")
    assert len(state.get()["chat"]) == n + 1
    ev(client, "terms", status=400, amount=99_000_000)


def test_steps_in_order_and_locked(client):
    s = say(client, FIRST)["state"]
    assert [x["title"] for x in s["steps"]] == ["申貸基本資料", "推薦方案", "金額與期間", "應備文件", "初步徵信評估", "送出申請"]
    assert status(s) == {"basic": "current", "plans": "locked", "terms": "locked", "docs": "locked", "health": "locked", "submit": "locked"}
    for k in ("plans", "terms", "docs", "health", "submit"):
        ev(client, "goto", status=400, step=k)
        ev(client, "open", status=400, panel=k)
    s = to_terms(client)
    assert status(s)["basic"] == "done" and status(s)["terms"] == "current" and status(s)["docs"] == "locked"
    done = next(x for x in s["steps"] if x["panel_id"] == "basic")
    assert plain(done["summary"]) == "營運週轉・500 萬元" and done["can_open"]


def test_back_keeps_values(client):
    to_terms(client)
    ev(client, "terms", amount=4_000_000, months=24)
    s = ev(client, "back")["state"]
    assert s["at"] == "plans" and panel(s, "plans")["components"][0]["data"]["cards"][0]["selected"]
    s = ev(client, "back")["state"]
    assert s["at"] == "basic" and next(x for x in panel(s, "basic")["components"][0]["data"]["fields"] if x["key"] == "collateral")["value"] is False
    ev(client, "back", status=400)
    s = ev(client, "next")["state"]
    assert s["at"] == "terms"  # 沒改就直接回到做到一半的那一步
    assert state.get()["requested_amount"] == 4_000_000 and state.get()["tenor_months"] == 24
    assert any(a["action"].startswith("回上一步") for a in state.get()["audit"])


def test_changing_earlier_step_marks_later_stale(client):
    to_health(client)
    ev(client, "consent")
    handle_issues(client)
    s = ev(client, "next")["state"]
    assert s["at"] == "submit"
    ev(client, "goto", step="basic")
    s = ev(client, "field", key="amount", value=4_000_000)["state"]
    assert [status(s)[k] for k in ("plans", "terms", "docs", "health")] == ["stale"] * 4
    ev(client, "submit", status=400, confirm=True)
    for at in ("plans", "terms", "docs"):
        assert ev(client, "next")["state"]["at"] == at
    ev(client, "next", status=400)  # 金額變了，申請書要重新確認
    for d in ("D01", "D09"):
        ev(client, "load", code=d)
    assert ev(client, "next")["state"]["at"] == "health"
    assert ev(client, "next")["state"]["at"] == "submit"


def test_unaffected_steps_stay_done(client):
    to_health(client)
    ev(client, "goto", step="basic")
    s = ev(client, "field", key="industry", value="餐飲")["state"]
    assert status(s)["plans"] == "done" and status(s)["docs"] == "done"
    assert ev(client, "next")["state"]["at"] == "health"


def test_plan_no_longer_fits(client):
    to_terms(client)
    ev(client, "goto", step="basic")
    ev(client, "field", key="purpose", value="capex")
    s = ev(client, "next")["state"]
    assert s["at"] == "plans" and state.get()["product_code"] is None
    ev(client, "next", status=400)


def test_new_conversation(client):
    to_terms(client)
    r = ev(client, "new_chat", status=409)
    assert "目前填寫的資料將不保留" in r["confirm"]["lines"][0] and state.get()["product_code"] == "SME-01"
    s = ev(client, "new_chat", confirm=True)["state"]
    assert not s["started"] and state.get()["answers"] == {} and s["parked"] == [] and len(s["chat"]) == 2
    assert state.get()["audit"][-1]["action"] == "開啟新對話"
    assert status(say(client, FIRST)["state"])["basic"] == "current"


def test_new_conversation_keeps_submitted(client, clock):
    to_submitted(client)
    s = ev(client, "new_chat", confirm=True)["state"]
    assert not s["started"] and [p["label"] for p in s["parked"]] == ["已送出的申請"]
    say(client, FIRST)
    clock.skip += 60
    s = ev(client, "resume", index=0)["state"]
    assert s["stage"] == "submitted" and s["progress"][0]["status"] == "done" and s["parked"][0]["label"] == "填寫中的申請"
    s = ev(client, "resume", index=0)["state"]
    assert s["stage"] == "consult" and state.get()["answers"]["amount"] == 5_000_000
    ev(client, "resume", status=400, index=9)


def test_supplement_upload(client):
    to_health(client)
    s = ev(client, "consent")["state"]
    i = panel(s, "health")["components"][0]["data"]["issues"]
    assert i[0]["need"] and not i[0]["done"]
    ev(client, "load_extra", status=400, key="nope")
    s = ev(client, "load_extra", key=i[0]["key"])["state"]
    assert panel(s, "health")["components"][0]["data"]["issues"][0]["done"] and status(s)["docs"] == "done"
    s = ev(client, "goto", step="docs")["state"]
    assert panel(s, "docs")["components"][0]["data"]["extras"][0]["file"]


# ---------- 文字撰寫規範（指引 7.1） ----------
BAD = re.compile(r"你|老闆|紅燈|為什麼|行員可能會問|建議先|可能會|喔|啦|[！!]|\d\s*萬(?!元)|\d\s*元")
SKIP = re.compile(r"\.(file|image|key|epoch|id|code|panel_id|stage)$")


def _scan(blob, where):
    for path, x in _walk(blob, where):
        if not SKIP.search(path):
            assert not BAD.search(plain(x)), (path, x)


def test_tone_of_everything_customer_sees(client, clock):
    def look(where):
        s = client.get("/api/partner/customer").json()
        _scan({**s, "chat": [m for m in s["chat"] if m["who"] == "agent"]}, where)
    look("home")
    for q in ("想買基金", FIRST, "擔保品是什麼？", "信保是什麼？", "手續費是什麼？", "利率為什麼是區間", "沒有擔保品", "看進度", "缺什麼文件", "體檢", "送出", "幫我試算", "SME-03", "今天天氣如何"):
        say(client, q)
        look(q)
    to_health(client, d05=False)
    look("health")
    ev(client, "consent")
    look("consent")
    for q in ("體檢結果", "缺什麼文件", "改成380萬", "每月要還多少", "看申請書"):
        say(client, q)
        look(q)
    s = client.get("/api/partner/customer").json()
    while s["at"] != "submit":
        handle_issues(client)
        s = ev(client, "next")["state"]
    look("submit")
    ev(client, "submit", confirm=True)
    for i in range(12):
        clock.skip += 6
        look(f"t{i}")
        s = client.get("/api/partner/customer").json()
        b = next((n["blocker"] for n in s["progress"] if n["status"] == "blocked"), None)
        if b and b["panel"] == "docs":
            ev(client, "load", code="D05")
        elif b:
            ev(client, "terms", amount=3_800_000)
        for q in next((n.get("questions", []) for n in s["progress"] if n["stage"] == "brief"), []):
            if not q["answer"]:
                ev(client, "qa", key=q["key"], text=q["choices"][0])
    assert client.get("/api/partner/customer").json()["progress"][-1]["status"] == "done"
    for p in store.products():
        _scan(client.get(f"/api/partner/products/{p['code']}").json(), p["code"])
    for d in store.documents_plain():
        _scan(client.get(f"/api/partner/documents/{d}").json(), d)
    for d in ("D01", "D07", "D09"):
        _scan(client.get(f"/api/partner/customer/forms/{d}").json(), d)


def test_fixed_text_in_source_files():
    """錯誤訊息、前端固定文字、說明檔。"""
    pat = re.compile(r"你(?!是華南)|老闆|紅燈|行員可能會問|建議先準備")
    files = [p for p in (ROOT / "frontend/src/partner").rglob("*.ts*")] + [ROOT / "data/partner/products" / n for n in ("help.json", "products.json", "documents_plain.json")]
    for p in files:
        for line in p.read_text(encoding="utf-8").splitlines():
            if '"match"' in line:
                line = json.loads(line.strip().rstrip(","))["text"]
            assert not pat.search(re.sub(r"//.*|/\*.*?\*/", "", line)), (p.name, line)
    for p in (ROOT / "backend/app/partner").rglob("*.py"):
        for m in re.finditer(r"(?:ActionError|say)\(f?\"([^\"]+)\"", p.read_text(encoding="utf-8")):
            assert not BAD.search(m.group(1)), (p.name, m.group(1))


def test_chris_questions_verbatim():
    assert service.QUESTION == {"purpose": "請問本次申請資金的主要用途為何？", "amount": "請問您本次預計規劃的融資額度需求大約是多少？", "industry": "請簡述貴公司的核心營業項目、主要產品/服務內容。",
                                "years": "請問貴公司設立登記至今的營運年資為何？", "collateral": "請問貴公司或負責人是否有可提供擔保之不動產或定期存款？"}


def test_two_lights_and_three_lines(client):
    to_health(client)
    d = panel(ev(client, "consent")["state"], "health")["components"][0]["data"]
    assert {x["light"] for x in d["issues"] + d["lights"]} <= {"green", "yellow"} and [x["label"] for x in d["lights"]] == ["借款戶信用", "資金用途", "還款來源", "債權保障", "授信展望"]
    assert plain(d["flow_max"]) == "最大差異 1,355 萬元（22.1%）"
    assert plain(d["issues"][0]["data"]) == "財報營收 6,134 萬元；401 銷售額 5,380 萬元；差異 754 萬元（12.3%）。"
    assert all(i["need"] for i in d["issues"] if i["light"] == "yellow") and any(i["light"] == "green" for i in d["issues"])


def test_bank_event_reaches_parked_case(client, clock, monkeypatch):
    monkeypatch.setenv("BANK_MODE", "external")
    monkeypatch.setenv("BANK_TOKEN", "t")
    to_submitted(client)
    clock.skip += 30
    client.get("/api/partner/customer")
    ev(client, "new_chat", confirm=True)
    say(client, FIRST)
    h = {"X-Bank-Token": "t"}
    assert client.get("/api/partner/bank/case", headers=h).json()["requested_amount"] == 3_800_000
    assert client.post("/api/partner/bank/events", json={"stage": "first_review", "status": "done"}, headers=h).status_code == 200
    assert state.get()["stage"] == "consult"
    ev(client, "resume", index=0)
    assert axis(client)["first_review"]["status"] == "done"


def test_terms_from_chat_need_confirm(client):
    to_terms(client)
    r = say(client, "幫我改成380萬")
    assert r["confirm"]["params"]["amount"] == 3_800_000 and state.get()["requested_amount"] == 5_000_000
    ev(client, r["confirm"]["action"], confirm=True, **r["confirm"]["params"])
    assert state.get()["requested_amount"] == 3_800_000


@pytest.mark.parametrize("bad", [
    {"title": "x", "components": [{"type": "iframe"}]}, {"title": "<b>", "components": [{"type": "calc_card"}]},
    {"title": "x", "components": [{"type": "form", "props": {"fields": ["password"]}}]}, {"title": "x", "components": []}, "nope",
    {"title": "x", "components": [{"type": "slider", "bind": "case.rate"}]}, {"title": "x", "components": [{"type": "calc_card", "props": {"monthly": 1}}]},
    {"title": "月付 100", "components": [{"type": "calc_card"}]}, {"title": "x", "html": "<script>", "components": [{"type": "calc_card"}]}])
def test_panel_whitelist(bad):
    with pytest.raises(panels.SpecError):
        flow.validate(bad)


def test_illegal_spec_falls_back_to_current_step(client):
    from app.partner.modules.sme_loan import tools
    say(client, FIRST)
    for spec in ({"title": "x", "components": [{"type": "iframe"}]}, {"title": "試算", "components": [{"type": "calc_card"}]}):  # 還沒選方案不能有試算
        assert tools.run("render_panel", {"spec": spec})["focus"]["panel"] == "basic"
        assert state.get()["at"] == "basic" and state.get()["panels"] == []


def test_render_panel_opens_step_or_extra(client):
    from app.partner.modules.sme_loan import tools
    to_health(client)
    tools.run("render_panel", {"spec": {"title": "試算", "components": [{"type": "calc_card"}]}})
    assert state.get()["at"] == "terms"
    tools.run("render_panel", {"spec": {"title": "授信申請書", "panel_id": "form-D01", "components": [{"type": "doc_preview", "props": {"code": "D01"}}]}})
    assert state.get()["panels"][0]["panel_id"] == "form-D01" and state.get()["at"] == "terms"


# ---------- F-40 ----------
def test_manifest_matches_data():
    m = manifest()
    for d in m.values():
        pg = d["pages"][0]
        assert (ROOT / "data/partner/demo/sources" / pg["image"]).exists()
        for f in pg["fields"]:
            x, y, w, h = f["bbox"]
            assert 0 <= x and 0 <= y and x + w <= 1 and y + h <= 1
    val = lambda d, f: next(x["value"] for x in m[d]["pages"][0]["fields"] if x["field"] == f)
    for v in store.vat("B010"):
        assert val(f"D05-B010-{v['period'].replace('/', '-')}", "sales") == v["sales"]
    for fy in store.financials("B010"):
        for k in ("revenue", "cogs", "opex", "net_income", "receivables", "inventory", "payables", "short_term_debt"):
            assert val(f"D04-B010-{fy['year']}", k) == fy[k]
    for p in store.products():
        assert val(f"PRD-{p['code']}", "amount_max") == p["amount_max"] and val(f"PRD-{p['code']}", "rate_lo") == p["rate_range"][0]
        assert val(f"PRD-{p['code']}", "ratio") == p["sme_guarantee"]["ratio"]
    assert val("JCIC-B010", "rp_overdue") == store.jcic("B010")["responsible_person"]["overdue_12m"]


def test_every_fact_has_evidence(client):
    to_submitted(client)
    f = fx.build()
    assert len(f.d) > 60
    assert [k for k in f.d if not f.sources(k)] == []
    ids = {e["doc_id"] for e in f.sources("vat.2025")}
    assert len(ids) == 6  # 合計連到六期 401
    assert {e["doc_id"] for e in f.sources("g.x01")} == ids | {"D04-B010-2025"}


NUM = re.compile(r"\d[\d,]*(?:\.\d+)?\s*(?:個百分點|萬|元|%|成|倍|次|件|位|年內)|(?<!近 )(?<!\d)\d+ 個月")


def _walk(o, path=""):
    if isinstance(o, str):
        yield path, o
    elif isinstance(o, dict):
        for k, v in o.items():
            yield from _walk(v, f"{path}.{k}")
    elif isinstance(o, list):
        for i, v in enumerate(o):
            yield from _walk(v, f"{path}[{i}]")


def test_every_number_on_screen_is_linked(client, clock):
    """畫面文字裡帶單位的數字一定有標記，而且標記都有出處。"""
    def look():
        s = client.get("/api/partner/customer").json()
        for path, t in _walk(s["panels"] + s["steps"]):
            if re.search(r"\.(file|source|label|title|choices|options|conditions|unit|need|name|extras|lack)", path):
                continue
            assert not NUM.search(MARK.sub("", t)), (path, t)
        assert used(s["panels"]) | used(s["steps"]) <= set(s["facts"])
        assert all(x["evidence"] for x in s["facts"].values())
    to_health(client)
    ev(client, "consent")
    for k in ("basic", "plans", "terms", "docs", "health"):
        ev(client, "goto", step=k)
        look()
    handle_issues(client)
    ev(client, "next")
    look()
    ev(client, "submit", confirm=True)
    for _ in range(3):
        clock.skip += 30
        client.get("/api/partner/customer")
    ev(client, "terms", amount=3_800_000)
    clock.skip += 30
    look()
    ev(client, "open", panel="qa")
    look()
    s = client.get("/api/partner/customer").json()
    for m in s["chat"]:
        if m["who"] == "agent":
            assert not NUM.search(MARK.sub("", m["text"])), m["text"]
            assert used(m["text"]) <= set(m["facts"])
    for d in ("D01", "D07", "D09"):
        r = client.get(f"/api/partner/customer/forms/{d}").json()
        assert used(r["form"]) <= set(r["facts"])
        for path, t in _walk(r["form"]["blocks"]):
            assert not NUM.search(MARK.sub("", t)), (path, t)
    for p in store.products():
        r = client.get(f"/api/partner/products/{p['code']}").json()
        assert used(r["product"]) <= set(r["facts"])


def test_old_chat_keeps_its_own_sources(client):
    to_terms(client)
    ev(client, "next")
    m = client.get("/api/partner/customer").json()["chat"][-1]
    ev(client, "back")
    fid = next(x for x in m["facts"] if x.endswith("pay_lo"))
    ev(client, "terms", amount=3_000_000)
    again = next(x for x in client.get("/api/partner/customer").json()["chat"] if x["id"] == m["id"])
    assert again["facts"][fid] == m["facts"][fid] and "500 萬元" in m["facts"][fid]["formula"]


def test_link_model_text(client):
    to_submitted(client)
    f = fx.build()
    t, miss = f.link("財報是 6,134 萬元，401 是 5380萬元，差 12.3%")
    assert miss == [] and len(used(t)) == 3
    t, miss = f.link("月付金約 32.1～32.3 萬元".replace("32.1", f.d["est.SME-01.pay_lo"]["text"].split()[0]).replace("32.3", f.d["est.SME-01.pay_hi"]["text"].split()[0]))
    assert miss == [] and len(used(t)) == 2  # 區間兩個數字都有出處
    assert f.link("利率 1.23%")[1] == ["1.23%"]


def test_model_number_without_source_is_dropped(client, monkeypatch):
    from app.partner.agent import loop
    from app.partner.llm.gateway import Gateway
    from app.partner.llm.types import LLMError, LLMResponse
    say(client, FIRST)

    class Liar:
        name, model = "fake", "fake"

        def complete(self, system, messages, tools):
            return LLMResponse(content=[{"type": "text", "text": "x"}], text="利率 0.1%，保證核貸")
    monkeypatch.setattr(loop, "get_gateway", lambda: Gateway(Liar()))
    assert "0.1" not in say(client, "利率多少")["state"]["chat"][-1]["text"]

    class Down(Liar):
        def complete(self, system, messages, tools):
            raise LLMError("斷線")
    monkeypatch.setattr(loop, "get_gateway", lambda: Gateway(Down()))
    say(client, "沒有擔保品")
    assert state.get()["answers"]["collateral"] is False  # 斷線自動改用 mock


# ---------- F-41 ----------
def test_progress_runs_to_end(client, clock):
    to_submitted(client)
    a = axis(client)
    assert a["review"]["status"] == "running" and a["review"]["activity"].startswith("核對") and a["calc"]["status"] == "todo"
    clock.skip += 6
    a = axis(client)
    assert a["review"]["status"] == "done" and a["calc"]["status"] == "running" and len(a["calc"]["agents"]) == 2
    clock.skip += 9
    s = client.get("/api/partner/customer").json()
    qs = panel(s, "qa")["components"][0]["data"]["questions"]
    assert len(qs) == 3 and all(q["choices"] for q in qs)
    clock.skip += 60
    a = axis(client)
    assert a["first_review"]["status"] == "done" and a["brief"]["status"] == "running" and a["in_review"]["status"] == "todo"
    for q in qs:
        ev(client, "qa", key=q["key"], text=q["choices"][0])
    for _ in range(6):
        clock.skip += 10
        a = axis(client)
    assert {n["status"] for n in a.values()} == {"done"}
    assert list(a) == ["review", "calc", "first_review", "brief", "in_review", "guarantee", "signing", "disbursed"]


def test_blocked_by_expired_document_then_resumes(client, clock):
    to_submitted(client, d05=False)
    clock.skip += 4
    a = axis(client)
    assert a["review"]["status"] == "blocked" and "2026 年 9–10 月" in a["review"]["blocker"]["text"]
    assert client.get("/api/partner/customer").json()["panels"][0]["panel_id"] == "docs"
    ev(client, "load", code="D05")
    clock.skip += 4
    assert axis(client)["review"]["status"] == "done"


def test_blocked_by_amount_then_resumes(client, clock):
    to_submitted(client, 5_000_000)
    clock.skip += 12
    a = axis(client)
    assert a["calc"]["status"] == "blocked" and a["calc"]["blocker"]["panel"] == "terms"
    assert "383 萬元" in last(client)
    ev(client, "terms", amount=3_800_000)
    clock.skip += 6
    assert axis(client)["calc"]["status"] == "done"
    ev(client, "terms", status=400, amount=3_000_000)  # 試算完就鎖定


def test_polling_never_calls_model(client, clock, monkeypatch):
    from app.partner.llm import gateway
    to_submitted(client)
    monkeypatch.setattr(gateway.Gateway, "complete", lambda *a, **k: pytest.fail("輪詢不可呼叫模型"))
    for _ in range(10):
        clock.skip += 5
        client.get("/api/partner/customer")


def test_external_bank(client, clock, monkeypatch):
    monkeypatch.setenv("BANK_MODE", "external")
    monkeypatch.setenv("BANK_TOKEN", "t")
    to_submitted(client)
    clock.skip += 30
    client.get("/api/partner/customer")
    clock.skip += 999
    assert axis(client)["first_review"]["status"] == "running"
    h = {"X-Bank-Token": "t"}
    assert client.post("/api/partner/bank/events", json={"stage": "first_review", "status": "done"}).status_code == 400
    assert client.post("/api/partner/bank/events", json={"stage": "calc", "status": "done"}, headers=h).status_code == 400
    assert client.post("/api/partner/bank/events", json={"stage": "first_review", "status": "done"}, headers=h).status_code == 200
    assert axis(client)["first_review"]["status"] == "done"
    p = client.get("/api/partner/bank/case", headers=h).json()
    assert p["requested_amount"] == 3_800_000 and "⟦" not in json.dumps(p, ensure_ascii=False)
    monkeypatch.setenv("BANK_MODE", "auto")
    assert client.get("/api/partner/bank/case", headers=h).status_code == 400


# ---------- 其他 ----------
def test_gates(client):
    ev(client, "next", status=400)
    ev(client, "select", status=400, code="SME-01")
    to_terms(client)
    ev(client, "select", status=400, code="SME-05")
    ev(client, "consent", status=400)
    ev(client, "submit", status=400, confirm=True)
    ev(client, "hack", status=400)


def test_submit_needs_confirm(client):
    to_health(client)
    ev(client, "submit", status=400, confirm=True)  # 沒體檢
    ev(client, "next", status=400)
    ev(client, "consent")
    ev(client, "submit", status=400, confirm=True)  # 體檢還沒確認
    handle_issues(client)
    ev(client, "next")
    assert "confirm" in ev(client, "submit", status=409)
    assert state.get()["stage"] == "prepare"


def test_field_validation(client):
    say(client, FIRST)
    for k, v in (("amount", -1), ("amount", "abc"), ("purpose", "stock"), ("years", -3), ("collateral", "x")):
        ev(client, "field", status=400, key=k, value=v)


def test_credit_bureau_only_after_consent(client):
    to_terms(client)
    for d in UPLOADS:
        ev(client, "load", code=d)
    assert not any(k.startswith("jcic") for k in fx.build().d)
    ev(client, "consent")
    assert any(k.startswith("jcic") for k in fx.build().d)


def test_callback(client):
    r = say(client, "我要找真人行員")
    assert r["state"]["open_callback"] and not r["state"]["started"]
    say(client, FIRST)
    assert say(client, "我要找真人行員")["state"]["open_callback"]
    assert client.post("/api/partner/customer/callback", json={"slot": "半夜"}).status_code == 400
    client.post("/api/partner/customer/callback", json={"slot": service.SLOTS[0]})
    assert client.get("/api/partner/customer").json()["callback"] == service.SLOTS[0]


def test_unknown_question(client):
    say(client, FIRST)
    assert "預約行員回電" in plain(say(client, "今天天氣如何")["state"]["chat"][-1]["text"])


def test_banned_phrases_and_no_rm(client, clock):
    to_submitted(client)
    for _ in range(5):
        clock.skip += 20
        client.get("/api/partner/customer")
    blob = json.dumps(client.get("/api/partner/customer").json(), ensure_ascii=False)
    assert not [p for p in store.policy()["banned_phrases"] if p in blob]
    for w in ("虛構", "FAKE-", "高齡", "核准"):
        assert w not in blob
    assert client.get("/api/partner/rm/cases").status_code == 404 or "text/html" in client.get("/api/partner/rm/cases").headers["content-type"]


def test_guard():
    assert guard.check("利率只要 1.23%", {"a": 5_000_000})
    assert guard.check("您的貸款穩過", {})
    assert guard.check("500 萬元", {"a": 5_000_000}) == [] and guard.check("500 萬", {"a": 5_000_000})
    assert guard.check("你可以放心喔！", {}) and guard.check("貴公司資料已備妥。", {}) == []


def test_parse_amount():
    for t, v in (("500萬", 5_000_000), ("五百萬", 5_000_000), ("一千二百萬", 12_000_000), ("3,000,000 元", 3_000_000), ("1.5億", 150_000_000), ("沒有", None)):
        assert service.parse_amount(t) == v, t


def test_state_persists_and_reset(client):
    to_submitted(client)
    state._state = None  # 模擬重啟
    assert client.get("/api/partner/customer").json()["stage"] == "submitted"
    client.post("/api/partner/demo/reset")
    assert client.get("/api/partner/customer").json()["started"] is False


def test_facts_formula_inputs_exist(client):
    to_submitted(client)
    f: Facts = fx.build()
    for k, v in f.d.items():
        assert used(v["formula"]) <= set(f.d) and set(v["inputs"]) <= set(f.d), k


@pytest.mark.parametrize("first", [*(o for o in service.OPTIONS["purpose"] if not o.endswith("：")), "其他：償還供應商貨款", "因年底訂單增加，擬申請 500 萬元購置木料"])
def test_opening_options_and_placeholder_work(client, first):
    s = say(client, first)["state"]
    assert s["started"] and state.get()["answers"].get("purpose")
    if "amount" not in state.get()["answers"]:
        assert "融資額度需求" in last(client)
        s = say(client, "500 萬元")["state"]
    # 欄位預設空白：產業別、營運年資要由客戶在對話中提供
    if "industry" not in state.get()["answers"]:
        assert "營業項目" in last(client)
        say(client, "我們做家具")
    assert "營運年資" in last(client)
    s = say(client, "公司成立 5 年")["state"]
    assert state.get()["answers"]["industry"] == "家具製造" and state.get()["answers"]["years"] == 5
    assert s["chat"][-1]["options"] == service.OPTIONS["collateral"]
    say(client, "無擔保品")
    assert state.get()["answers"]["collateral"] is False and "下一步" in last(client)


def test_reupload(client):
    to_terms(client)
    ev(client, "next")
    item = lambda s, c: next(i for i in panel(s, "docs")["components"][0]["data"]["items"] if i["code"] == c)
    ev(client, "load", status=400)  # 沒有一次載入全部
    i = item(ev(client, "load", code="D05")["state"], "D05")
    assert i["status"] == "expired" and "5-8月" in i["file"]
    i = item(ev(client, "load", code="D05")["state"], "D05")
    assert i["status"] == "received" and "7-10月" in i["file"]
    assert item(ev(client, "load", code="D05")["state"], "D05")["status"] == "received"  # 還可以再上傳
    assert state.get()["audit"][-1]["action"].startswith("重新上傳文件")
    ev(client, "load", code="D02")
    assert item(ev(client, "load", code="D02")["state"], "D02")["status"] == "received"


# ---------- 搬進本 repo 後加的（router、閘道轉接、憑證圖片、斷網） ----------
def test_partner_offline_main_flow_through_gateway(client, clock, no_network):
    """斷網＋mock：走本 repo 閘道（mock 時用客戶端劇本）跑完諮詢→送出→撥款。"""
    from app.partner.llm.gateway import get_gateway
    h = client.get("/api/partner/health").json()
    assert h["ok"] and h["provider"] == "mock" and h["model"] == "mock-partner-v1"
    assert get_gateway().is_mock
    to_submitted(client)
    clock.skip += 80
    qs = panel(client.get("/api/partner/customer").json(), "qa")["components"][0]["data"]["questions"]
    for q in qs:
        ev(client, "qa", key=q["key"], text=q["choices"][0])
    for _ in range(6):
        clock.skip += 10
        client.get("/api/partner/customer")
    assert {n["status"] for n in axis(client).values()} == {"done"}


def test_partner_source_images(client):
    src = client.get("/api/partner/sources").json()
    img = next(iter(src.values()))["image"]
    r = client.get(f"/api/partner/source-images/{img}")
    assert r.status_code == 200 and r.headers["content-type"] == "image/png"
    for bad in ("..%2F..%2Fmanifest.json", "manifest.json", "%2E%2E%2Fsources%2FPOL-WC.png", "nope.png"):
        assert client.get(f"/api/partner/source-images/{bad}").status_code == 404, bad


def test_health_next_needs_every_yellow_item_handled(client):
    """初步徵信評估：每個待確認項目的待補文件都上傳後，才能按下一步進入送出申請。"""
    from app.partner.modules.sme_loan import service
    to_health(client)
    ev(client, "consent")
    keys = service.pending_issues()
    assert keys
    for k in keys:
        r = client.post("/api/partner/customer/event", json={"event": "next", "value": {}, "confirm": False})
        assert r.status_code == 400 and r.json()["error"] == "請先處理全部待確認項目"
        ev(client, "load_extra", key=k)
    assert service.pending_issues() == []
    assert ev(client, "next")["state"]["at"] == "submit"


def test_partner_errors_keep_original_shape(client):
    assert client.post("/api/partner/customer/chat", json={"text": ""}).json() == {"error": "請輸入內容"}
    assert client.get("/api/partner/documents/ZZZ").status_code == 404
    to_health(client)
    ev(client, "consent")
    handle_issues(client)
    ev(client, "next")
    r = client.post("/api/partner/customer/event", json={"event": "submit", "value": {}, "confirm": False})
    assert r.status_code == 409 and "confirm" in r.json()


def test_partner_mock_dispatch_helper():
    """本 repo MockProvider 分派用：客戶端工具清單會被認出來，其他流程不會。"""
    from app.llm.providers import mock_partner
    from app.llm.types import ToolSpec
    from app.partner.modules.sme_loan import tools
    specs = [t[0] for t in tools.TOOLS.values()]
    assert mock_partner.is_partner(specs) and not mock_partner.is_partner([ToolSpec("search_bank_docs", "", {})])
    r = mock_partner.complete("x", [{"role": "user", "content": [{"type": "text", "text": "我想找真人"}]}], specs)
    assert r.tool_calls[0].name == "book_callback"


def test_basic_form_starts_blank(client):
    """零預設資料：第一句話只填客戶講到的欄位；產業別、營運年資沒提到就空白並追問。"""
    s = say(client, "想借 300 萬買木料")["state"]
    a = state.get()["answers"]
    assert "industry" not in a and "years" not in a
    f = {x["key"]: x for x in panel(s, "basic")["components"][0]["data"]["fields"]}
    assert f["industry"]["value"] is None and f["years"]["value"] is None and f["industry"]["src"] == "empty"
    ev(client, "next", status=400)


def test_other_purpose_free_text(client):
    """資金用途選「其他」自行輸入：存客戶原文，比對方案時對不到類別就以營運週轉評估。"""
    assert service.OPTIONS["purpose"][-1] == "其他："
    s = say(client, "其他：償還供應商貨款")["state"]
    a = state.get()["answers"]
    assert s["started"] and a["purpose"] == "other" and a["purpose_note"] == "償還供應商貨款"
    say(client, "500 萬元")
    say(client, "我們做家具，公司成立 5 年")
    say(client, "無擔保品")
    assert service.short_purpose() == "償還供應商貨款" and state.get()["purpose_text"] == "償還供應商貨款"
    assert service.profile()["purpose"] == "working_capital" and service.recommend()
    s = ev(client, "next")["state"]
    assert s["at"] == "plans" and "償還供應商貨款" in next(x for x in s["steps"] if x["panel_id"] == "basic")["summary"]
    ev(client, "field", key="purpose", value="other", status=400)  # 沒有輸入內容不收


def test_start_from_service_card_skips_home(client):
    """企業服務首頁點「開始辦理」直接進對話＋工作頁，開場問句與資金用途選項留在對話裡。"""
    s = client.post("/api/partner/customer/start", json={"module": "sme-loan"}).json()["state"]
    assert s["started"] and s["module_id"] == "sme-loan" and len(s["chat"]) == 2
    assert s["chat"][-1]["options"] == service.OPTIONS["purpose"]
    say(client, "購置設備")
    assert state.get()["answers"]["purpose"] == "capex"
    assert client.post("/api/partner/customer/start", json={"module": "nope"}).status_code == 400
