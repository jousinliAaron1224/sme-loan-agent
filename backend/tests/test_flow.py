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
    return next(p for p in s["panels"] if p["panel_id"] == pid)


def to_terms(c):
    say(c, FIRST)
    say(c, "沒有擔保品")
    ev(c, "confirm_form")
    return ev(c, "select", code="SME-01")


def to_submitted(c, amount=3_800_000, d05=True):
    to_terms(c)
    ev(c, "next_docs")
    ev(c, "load")
    for d in ["D10", "D01", "D07", "D09"] + (["D05"] if d05 else []):
        ev(c, "load", code=d)
    ev(c, "consent")
    ev(c, "terms", amount=amount)
    return ev(c, "submit", confirm=True)


def axis(c):
    return {n["stage"]: n for n in c.get("/api/customer").json()["progress"]}


# ---------- F-42 ----------
def test_before_first_message_only_chat(client):
    s = client.get("/api/customer").json()
    assert not s["started"] and s["panels"] == [] and s["progress"] == []


def test_first_message_grows_panel_with_prefill(client):
    s = say(client, FIRST)["state"]
    assert s["started"] and s["module"] == "企業貸款"
    f = {x["key"]: x for x in panel(s, "basic")["components"][0]["data"]["fields"]}
    assert f["purpose"]["value"] == "working_capital" and f["amount"]["value"] == 5_000_000 and f["amount"]["src"] == "ai"
    assert f["years"]["value"] == 5 and f["collateral"]["value"] is None
    ev(client, "confirm_form", status=400)  # 還有一格沒填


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


def test_slider_reply_rules(client):
    to_terms(client)
    n = len(client.get("/api/customer").json()["chat"])
    ev(client, "terms", amount=5_100_000)  # 小幅調整不回話
    assert len(client.get("/api/customer").json()["chat"]) == n
    ev(client, "terms", amount=3_000_000)
    assert "調到 300 萬，每月約還" in last(client)
    ev(client, "terms", status=400, amount=99_000_000)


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


def test_illegal_spec_falls_back_to_default(client):
    from app.modules.sme_loan import tools
    say(client, FIRST)
    tools.run("render_panel", {"spec": {"title": "x", "components": [{"type": "iframe"}]}})
    assert state.get()["panels"][0]["panel_id"] == "basic"
    tools.run("render_panel", {"spec": {"title": "試算", "components": [{"type": "calc_card"}]}})  # 還沒選方案不能有試算
    assert state.get()["panels"][0]["panel_id"] == "basic"


def test_new_panel_on_top_old_collapsed(client):
    s = to_terms(client)["state"]
    assert [p["panel_id"] for p in s["panels"]] == ["terms", "plans", "basic"]
    assert [p["open"] for p in s["panels"]] == [True, False, False]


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
    to_submitted(client, 5_000_000)
    for _ in range(3):
        clock.skip += 30
        client.get("/api/customer")
    ev(client, "terms", amount=3_800_000)
    clock.skip += 30
    for pid in ("plans", "terms", "health", "qa"):
        try:
            ev(client, "open", panel=pid)
        except AssertionError:
            continue
        s = client.get("/api/customer").json()
        for path, t in _walk(s["panels"]):
            if re.search(r"\.(file|source|label|title|choices|options)", path):
                continue
            assert not NUM.search(MARK.sub("", t)), (path, t)
        assert used(s["panels"]) <= set(s["facts"])
        assert all(x["evidence"] for x in s["facts"].values())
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
    m = client.get("/api/customer").json()["chat"][-1]
    fid = next(x for x in m["facts"] if x.endswith("pay_lo"))
    ev(client, "terms", amount=3_000_000)
    again = next(x for x in client.get("/api/customer").json()["chat"] if x["id"] == m["id"])
    assert again["facts"][fid] == m["facts"][fid] and "500 萬" in m["facts"][fid]["formula"]


def test_link_model_text(client):
    to_submitted(client)
    f = fx.build()
    t, miss = f.link("財報是 6,134 萬，401 是 5380萬，差 14.0%")
    assert miss == [] and len(used(t)) == 3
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
    assert a["review"]["status"] == "blocked" and "2026 年 9–10 月的 401" in a["review"]["blocker"]["text"]
    assert client.get("/api/customer").json()["panels"][0]["panel_id"] == "docs"
    ev(client, "load", code="D05")
    clock.skip += 4
    assert axis(client)["review"]["status"] == "done"


def test_blocked_by_amount_then_resumes(client, clock):
    to_submitted(client, 5_000_000)
    clock.skip += 12
    a = axis(client)
    assert a["calc"]["status"] == "blocked" and a["calc"]["blocker"]["panel"] == "terms"
    assert "383 萬" in last(client)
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
    ev(client, "confirm_form", status=400)
    ev(client, "select", status=400, code="SME-01")
    to_terms(client)
    ev(client, "select", status=400, code="SME-05")
    ev(client, "consent", status=400)
    ev(client, "submit", status=400, confirm=True)
    ev(client, "hack", status=400)


def test_submit_needs_confirm(client):
    to_terms(client)
    ev(client, "load")
    for d in ("D10", "D01", "D07", "D09"):
        ev(client, "load", code=d)
    ev(client, "submit", status=400, confirm=True)  # 沒體檢
    ev(client, "consent")
    assert "confirm" in ev(client, "submit", status=409)
    assert state.get()["stage"] == "prepare"


def test_field_validation(client):
    say(client, FIRST)
    for k, v in (("amount", -1), ("amount", "abc"), ("purpose", "stock"), ("years", -3), ("collateral", "x")):
        ev(client, "field", status=400, key=k, value=v)


def test_credit_bureau_only_after_consent(client):
    to_terms(client)
    ev(client, "load")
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
    assert guard.check("500 萬", {"a": 5_000_000}) == []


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
