import json
import re
import subprocess
from pathlib import Path

import pytest

from app import panels, state
from app.engine import store
from app.evidence import MARK, Facts, manifest, plain, used
from app.llm import guard
from app.modules import registry
from app.modules.sme_loan import facts as fx
from app.modules.sme_loan import flow, service

ROOT = Path(__file__).resolve().parents[2]
UPLOADS = ["D02", "D03", "D04", "D05", "D10"]
FIRST = "我做家具的，年底接了大單，想借500萬買木料"


def ev(c, name, status=200, confirm=False, **value):
    r = c.post("/api/customer/event", json={"event": name, "value": value, "confirm": confirm})
    assert r.status_code == status, (name, r.status_code, r.text)
    return r.json()


def say(c, text):
    r = c.post("/api/customer/chat", json={"text": text})
    assert r.status_code == 200, r.text
    return r.json()


def last(c):
    return plain(c.get("/api/customer").json()["chat"][-1]["text"])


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


def to_submitted(c, amount=3_800_000, d05=True):
    to_health(c, d05)
    ev(c, "consent")
    ev(c, "next")
    if amount != 5_000_000:
        ev(c, "goto", step="terms")
        ev(c, "terms", amount=amount)
        ev(c, "next")
        for d in ("D01", "D09"):
            ev(c, "load", code=d)
        ev(c, "next")
        ev(c, "next")
    return ev(c, "submit", confirm=True)["state"]


def axis(c):
    return {n["stage"]: n for n in c.get("/api/customer").json()["progress"]}


# ---------- F-42 ----------
def test_before_first_message_only_chat(client):
    s = client.get("/api/customer").json()
    assert not s["started"] and s["panels"] == [] and s["steps"] == [] and s["progress"] == []


def test_first_message_grows_panel_with_prefill(client):
    s = say(client, FIRST)["state"]
    assert s["started"] and s["module"] == "企業貸款"
    f = {x["key"]: x for x in panel(s, "basic")["components"][0]["data"]["fields"]}
    assert f["purpose"]["value"] == "working_capital" and f["amount"]["value"] == 5_000_000 and f["amount"]["src"] == "ai"
    assert f["years"]["value"] == 5 and f["collateral"]["value"] is None
    ev(client, "next", status=400)  # 還有一格沒填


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
    assert [x["title"] for x in s["steps"]] == ["申貸基本資料", "推薦方案", "金額與期間", "應備文件", "送件前體檢", "送出申請"]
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
        s = client.get("/api/customer").json()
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
    s = client.get("/api/customer").json()
    while s["at"] != "submit":
        s = ev(client, "next")["state"]
    look("submit")
    ev(client, "submit", confirm=True)
    for i in range(12):
        clock.skip += 6
        look(f"t{i}")
        s = client.get("/api/customer").json()
        b = next((n["blocker"] for n in s["progress"] if n["status"] == "blocked"), None)
        if b and b["panel"] == "docs":
            ev(client, "load", code="D05")
        elif b:
            ev(client, "terms", amount=3_800_000)
        for q in next((n.get("questions", []) for n in s["progress"] if n["stage"] == "brief"), []):
            if not q["answer"]:
                ev(client, "qa", key=q["key"], text=q["choices"][0])
    assert client.get("/api/customer").json()["progress"][-1]["status"] == "done"
    for p in store.products():
        _scan(client.get(f"/api/products/{p['code']}").json(), p["code"])
    for d in store.documents_plain():
        _scan(client.get(f"/api/documents/{d}").json(), d)
    for d in ("D01", "D07", "D09"):
        _scan(client.get(f"/api/customer/forms/{d}").json(), d)


def test_fixed_text_in_source_files():
    """錯誤訊息、前端固定文字、說明檔。"""
    pat = re.compile(r"你(?!是華南)|老闆|紅燈|行員可能會問|建議先準備")
    files = [p for p in (ROOT / "frontend/src").rglob("*.ts*")] + [ROOT / "data/products" / n for n in ("help.json", "products.json", "documents_plain.json")]
    for p in files:
        for line in p.read_text(encoding="utf-8").splitlines():
            if '"match"' in line:
                line = json.loads(line.strip().rstrip(","))["text"]
            assert not pat.search(re.sub(r"//.*|/\*.*?\*/", "", line)), (p.name, line)
    for p in (ROOT / "backend/app").rglob("*.py"):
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
    client.get("/api/customer")
    ev(client, "new_chat", confirm=True)
    say(client, FIRST)
    h = {"X-Bank-Token": "t"}
    assert client.get("/api/bank/case", headers=h).json()["requested_amount"] == 3_800_000
    assert client.post("/api/bank/events", json={"stage": "first_review", "status": "done"}, headers=h).status_code == 200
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
    from app.modules.sme_loan import tools
    say(client, FIRST)
    for spec in ({"title": "x", "components": [{"type": "iframe"}]}, {"title": "試算", "components": [{"type": "calc_card"}]}):  # 還沒選方案不能有試算
        assert tools.run("render_panel", {"spec": spec})["focus"]["panel"] == "basic"
        assert state.get()["at"] == "basic" and state.get()["panels"] == []


def test_render_panel_opens_step_or_extra(client):
    from app.modules.sme_loan import tools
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
        assert (ROOT / "data/demo/sources" / pg["image"]).exists()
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
        s = client.get("/api/customer").json()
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
    ev(client, "next")
    look()
    ev(client, "submit", confirm=True)
    for _ in range(3):
        clock.skip += 30
        client.get("/api/customer")
    ev(client, "terms", amount=3_800_000)
    clock.skip += 30
    look()
    ev(client, "open", panel="qa")
    look()
    s = client.get("/api/customer").json()
    for m in s["chat"]:
        if m["who"] == "agent":
            assert not NUM.search(MARK.sub("", m["text"])), m["text"]
            assert used(m["text"]) <= set(m["facts"])
    for d in ("D01", "D07", "D09"):
        r = client.get(f"/api/customer/forms/{d}").json()
        assert used(r["form"]) <= set(r["facts"])
        for path, t in _walk(r["form"]["blocks"]):
            assert not NUM.search(MARK.sub("", t)), (path, t)
    for p in store.products():
        r = client.get(f"/api/products/{p['code']}").json()
        assert used(r["product"]) <= set(r["facts"])


def test_old_chat_keeps_its_own_sources(client):
    to_terms(client)
    ev(client, "next")
    m = client.get("/api/customer").json()["chat"][-1]
    ev(client, "back")
    fid = next(x for x in m["facts"] if x.endswith("pay_lo"))
    ev(client, "terms", amount=3_000_000)
    again = next(x for x in client.get("/api/customer").json()["chat"] if x["id"] == m["id"])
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
    from app.agent import loop
    from app.llm.gateway import Gateway
    from app.llm.types import LLMError, LLMResponse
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
    s = client.get("/api/customer").json()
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
    assert client.get("/api/customer").json()["panels"][0]["panel_id"] == "docs"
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
    from app.llm import gateway
    to_submitted(client)
    monkeypatch.setattr(gateway.Gateway, "complete", lambda *a, **k: pytest.fail("輪詢不可呼叫模型"))
    for _ in range(10):
        clock.skip += 5
        client.get("/api/customer")


def test_external_bank(client, clock, monkeypatch):
    monkeypatch.setenv("BANK_MODE", "external")
    monkeypatch.setenv("BANK_TOKEN", "t")
    to_submitted(client)
    clock.skip += 30
    client.get("/api/customer")
    clock.skip += 999
    assert axis(client)["first_review"]["status"] == "running"
    h = {"X-Bank-Token": "t"}
    assert client.post("/api/bank/events", json={"stage": "first_review", "status": "done"}).status_code == 400
    assert client.post("/api/bank/events", json={"stage": "calc", "status": "done"}, headers=h).status_code == 400
    assert client.post("/api/bank/events", json={"stage": "first_review", "status": "done"}, headers=h).status_code == 200
    assert axis(client)["first_review"]["status"] == "done"
    p = client.get("/api/bank/case", headers=h).json()
    assert p["requested_amount"] == 3_800_000 and "⟦" not in json.dumps(p, ensure_ascii=False)
    monkeypatch.setenv("BANK_MODE", "auto")
    assert client.get("/api/bank/case", headers=h).status_code == 400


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
    assert client.post("/api/customer/callback", json={"slot": "半夜"}).status_code == 400
    client.post("/api/customer/callback", json={"slot": service.SLOTS[0]})
    assert client.get("/api/customer").json()["callback"] == service.SLOTS[0]


def test_unknown_question(client):
    say(client, FIRST)
    assert "預約行員回電" in plain(say(client, "今天天氣如何")["state"]["chat"][-1]["text"])


def test_banned_phrases_and_no_rm(client, clock):
    to_submitted(client)
    for _ in range(5):
        clock.skip += 20
        client.get("/api/customer")
    blob = json.dumps(client.get("/api/customer").json(), ensure_ascii=False)
    assert not [p for p in store.policy()["banned_phrases"] if p in blob]
    for w in ("虛構", "FAKE-", "高齡", "核准"):
        assert w not in blob
    assert client.get("/api/rm/cases").status_code == 404 or "text/html" in client.get("/api/rm/cases").headers["content-type"]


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
    assert client.get("/api/customer").json()["stage"] == "submitted"
    client.post("/api/demo/reset")
    assert client.get("/api/customer").json()["started"] is False


def test_bedrock_message_conversion_and_tools(monkeypatch):
    """用假的 boto3 client 檢查 Converse 格式，不打真的模型。"""
    import boto3

    from app.llm.providers.bedrock_provider import BedrockProvider
    from app.modules.sme_loan import tools
    seen = {}

    class Fake:
        def converse(self, **kw):
            seen.update(kw)
            return {"stopReason": "tool_use", "output": {"message": {"content": [{"text": "好"}, {"toolUse": {"toolUseId": "t1", "name": "status", "input": {}}}]}}}
    monkeypatch.setattr(boto3, "client", lambda *a, **k: Fake())
    r = BedrockProvider("some-model", "us-east-1").complete("sys", [
        {"role": "user", "content": [{"type": "text", "text": "進度"}]}, {"role": "assistant", "content": [{"type": "tool_use", "id": "a", "name": "x", "input": {}}]},
        {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "a", "content": "{}"}]}], [t[0] for t in tools.TOOLS.values()])
    assert r.tool_calls[0].name == "status" and seen["messages"][2]["content"][0]["toolResult"]["toolUseId"] == "a"
    assert len(seen["toolConfig"]["tools"]) == len(tools.TOOLS)


def test_no_secrets_in_repo():
    pat = re.compile(rb"AKIA[0-9A-Z]{16}|ASIA[0-9A-Z]{16}|sk-ant-[A-Za-z0-9_-]{10,}|aws_secret_access_key\s*=\s*\S{20,}", re.I)
    files = subprocess.run(["git", "ls-files", "-co", "--exclude-standard"], cwd=ROOT, capture_output=True, text=True).stdout.splitlines()
    assert [f for f in files if (ROOT / f).is_file() and pat.search((ROOT / f).read_bytes())] == []


def test_llm_only_in_gateway():
    for p in (ROOT / "backend/app").rglob("*.py"):
        if "providers" not in p.parts:
            assert not re.search(r"^\s*(import|from) (anthropic|boto3)", p.read_text(encoding="utf-8"), re.M), p


def test_facts_formula_inputs_exist(client):
    to_submitted(client)
    f: Facts = fx.build()
    for k, v in f.d.items():
        assert used(v["formula"]) <= set(f.d) and set(v["inputs"]) <= set(f.d), k


@pytest.mark.parametrize("first", [*service.OPTIONS["purpose"], "因年底訂單增加，擬申請 500 萬元購置木料"])
def test_opening_options_and_placeholder_work(client, first):
    s = say(client, first)["state"]
    assert s["started"] and state.get()["answers"].get("purpose")
    if "amount" not in state.get()["answers"]:
        assert "融資額度需求" in last(client)
        s = say(client, "500 萬元")["state"]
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
