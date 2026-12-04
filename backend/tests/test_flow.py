import json
import re
import subprocess
from pathlib import Path

from app import service, state
from app.engine import store
from app.llm import guard

ROOT = Path(__file__).resolve().parents[2]


def post(c, action, role="customer", case="CR-001", status=200, **body):
    base = f"/api/customer/{case}" if role == "customer" else f"/api/rm/cases/{case}"
    r = c.post(f"{base}/{action}", json=body)
    assert r.status_code == status, (action, r.status_code, r.text)
    return r.json()


def to_submitted(c):
    for k, v in (("purpose", "working_capital"), ("amount", 5_000_000), ("industry", "家具製造"), ("years", 5), ("collateral", False)):
        post(c, "answer", key=k, value=v)
    post(c, "select", code="SME-01")
    post(c, "load")
    for d in ("D05", "D10", "D01", "D07", "D09"):
        post(c, "load", code=d)
    post(c, "check")
    post(c, "submit", confirm=True)


def test_main_line(client):
    c = client
    to_submitted(c)
    assert "CR-001" in [x["case_id"] for x in c.get("/api/rm/cases").json()["cases"] if x["stage"] == "rm_review"]
    assert "confirm" in post(c, "return", "rm", status=409, codes=["D05"])
    post(c, "return", "rm", codes=["D05", "S05"], confirm=True)
    s = c.get("/api/customer").json()
    assert s["stage"] == "supplement"
    assert [t["title"] for t in s["todos"]][0] == "請跟記帳士拿 2026 年 9–10 月的 401 報表"
    post(c, "submit", status=400, confirm=True)  # 待辦沒做完不能送
    for t in s["todos"]:
        post(c, "todo", id=t["id"], text="年底出貨，發票隔年才開")
    post(c, "submit", confirm=True)
    assert "150%" in post(c, "review", "rm", status=400)["error"]  # 額度超過內規上限
    post(c, "return", "rm", codes=["S11"], confirm=True)
    t = c.get("/api/customer").json()["todos"][0]
    assert t["title"] == "請把申請金額調整到 383 萬以下"
    post(c, "todo", id=t["id"], text="500", status=400)
    post(c, "todo", id=t["id"], text="380")
    post(c, "submit", confirm=True)
    assert "confirm" in post(c, "review", "rm", status=409)
    post(c, "review", "rm", confirm=True)
    assert c.get("/api/customer").json()["stage"] == "in_review"
    actions = [a["action"] for a in c.get("/api/rm/cases/CR-001").json()["audit"]]
    assert {"送出給行員", "退回補件", "補件送回行員", "核准送審"} <= set(actions)
    c.post("/api/demo/reset")
    assert c.get("/api/customer").json()["stage"] == "consult"


def test_gates(client):
    c = client
    post(c, "select", status=400, **{})
    post(c, "submit", status=400, confirm=True)
    post(c, "review", "rm", status=400, confirm=True)
    post(c, "return", "rm", status=400, codes=["D05"], confirm=True)
    for k, v in (("purpose", "working_capital"), ("amount", 5_000_000), ("industry", "家具製造"), ("years", 5), ("collateral", False)):
        post(c, "answer", key=k, value=v)
    assert "不符合" in c.post("/api/customer/CR-001/select", json={"code": "SME-05"}).json()["error"]
    post(c, "select", code="SME-01")
    post(c, "check", status=400)
    post(c, "load")
    post(c, "check")
    post(c, "submit", status=400, confirm=True)  # 缺件不能送


def test_answer_validation(client):
    for k, v in (("amount", -1), ("amount", "abc"), ("purpose", "stock"), ("years", -3), ("hack", 1)):
        post(client, "answer", status=400, key=k, value=v)


def test_chat_extracts_several_answers(client):
    s = post(client, "chat", text="我做家具的，接了大單想借500萬買木料，沒有擔保品")["state"]
    assert {a["key"] for a in s["answers"]} == {"purpose", "amount", "industry", "collateral"}
    assert s["question"]["key"] == "years"
    s = post(client, "answer", key="years", value=5)["state"]
    assert [p["code"] for p in s["recommend"]] == ["SME-01", "SME-03"]


def test_chat_write_needs_confirm(client):
    r = post(client, "chat", text="我要找真人行員")
    assert r["confirm"]["action"] == "handoff" and not r["state"]["handoff"]
    post(client, "handoff", confirm=True)
    rm = client.get("/api/rm/cases/CR-001").json()
    assert "企業主想找真人行員" in rm["thread"][0]["text"]


def test_unknown_question_goes_to_human(client):
    assert "找真人行員" in post(client, "chat", text="今天天氣如何")["state"]["chat"][-1]["text"]


def test_banned_phrases(client):
    to_submitted(client)
    post(client, "return", "rm", status=400, codes=["D05"], note="補完就穩過", confirm=True)
    blob = json.dumps([client.get("/api/customer").json()] + [client.get(f"/api/rm/cases/CR-{i:03d}{u}").json() for i in range(1, 11)
                                                              for u in ("", "/report", "/guarantee")], ensure_ascii=False)
    assert not [p for p in store.policy()["banned_phrases"] if p in blob]
    assert "虛構" not in blob and "FAKE-" not in blob and "高齡" not in blob


def test_customer_never_sees_rm_internals(client):
    to_submitted(client)
    s = client.get("/api/customer").json()
    blob = json.dumps(s, ensure_ascii=False)
    for w in ("rm_question", '"score"', "待 RM 確認", "展望分數 55；", "opinion", "audit"):
        assert w not in blob
    assert "核准" not in json.dumps(s["chat"], ensure_ascii=False)


def test_guard():
    assert guard.check("每月約還 422,558 元，信保保 8 成", {"m": 422558, "r": 0.8, "t": "8 成"}) == []
    assert guard.check("500 萬", {"a": 5_000_000}) == []
    assert guard.check("利率只要 1.23%", {"a": 5_000_000})
    assert guard.check("您的貸款穩過", {})


def test_hallucinating_model_falls_back(client, monkeypatch):
    from app.agent import loop
    from app.llm.gateway import Gateway
    from app.llm.types import LLMError, LLMResponse

    class Liar:
        name, model = "fake", "fake"

        def complete(self, system, messages, tools):
            return LLMResponse(content=[{"type": "text", "text": "x"}], text="利率 0.1%，保證核貸")

    monkeypatch.setattr(loop, "get_gateway", lambda: Gateway(Liar()))
    assert "0.1" not in post(client, "chat", text="利率多少")["state"]["chat"][-1]["text"]

    class Down(Liar):
        def complete(self, system, messages, tools):
            raise LLMError("斷線")

    monkeypatch.setattr(loop, "get_gateway", lambda: Gateway(Down()))
    s = post(client, "chat", text="我想借500萬買木料")["state"]
    assert {a["key"] for a in s["answers"]} == {"purpose", "amount"}


def test_products_json_drives_screen(client, monkeypatch):
    import copy
    data = copy.deepcopy(store.load("products/products.json"))
    data["items"][0]["rate_range"] = [9.1, 9.9]
    real = store.load
    monkeypatch.setattr(store, "load", lambda rel: data if rel == "products/products.json" else real(rel))
    assert client.get("/api/products/SME-01").json()["rate_range"] == [9.1, 9.9]


def test_parse_amount():
    for t, v in (("500萬", 5_000_000), ("五百萬", 5_000_000), ("一千二百萬", 12_000_000), ("3,000,000 元", 3_000_000), ("1.5億", 150_000_000), ("沒有", None)):
        assert service.parse_amount(t) == v, t


def test_audit_survives_and_state_persists(client):
    to_submitted(client)
    state._state = None  # 模擬重啟
    assert client.get("/api/customer").json()["stage"] == "rm_review"


def test_no_secrets_in_repo():
    pat = re.compile(rb"AKIA[0-9A-Z]{16}|ASIA[0-9A-Z]{16}|sk-ant-[A-Za-z0-9_-]{10,}|aws_secret_access_key\s*=\s*\S{20,}", re.I)
    files = subprocess.run(["git", "ls-files", "-co", "--exclude-standard"], cwd=ROOT, capture_output=True, text=True).stdout.splitlines()
    bad = [f for f in files if (ROOT / f).is_file() and pat.search((ROOT / f).read_bytes())]
    assert bad == []


def test_llm_only_in_gateway():
    for p in (ROOT / "backend/app").rglob("*.py"):
        if "providers" not in p.parts:
            assert not re.search(r"^\s*(import|from) (anthropic|boto3)", p.read_text(encoding="utf-8"), re.M), p


def test_rm_sees_no_credit_data_before_consent(client):
    c = client
    for k, v in (("purpose", "working_capital"), ("amount", 5_000_000), ("industry", "家具製造"), ("years", 5), ("collateral", False)):
        post(c, "answer", key=k, value=v)
    post(c, "select", code="SME-01")
    v = c.get("/api/rm/cases/CR-001").json()
    assert v["questions"] == [] and v["fivep"] == [] and not v["ready"]
    assert c.get("/api/rm/cases/CR-001/report").status_code == 400
    assert "還沒同意" in post(c, "chat", "rm", text="待確認問題有哪些")["state"]["chat"][-1]["text"]


def test_bedrock_message_conversion_and_tools(monkeypatch):
    """用假的 boto3 client 檢查 Converse 格式，不打真的模型。"""
    import boto3

    from app.llm.providers.bedrock_provider import BedrockProvider
    from app.tools import registry
    seen = {}

    class Fake:
        def converse(self, **kw):
            seen.update(kw)
            return {"stopReason": "tool_use", "output": {"message": {"content": [
                {"text": "好"}, {"toolUse": {"toolUseId": "t1", "name": "get_case_status", "input": {}}}]}}}

    monkeypatch.setattr(boto3, "client", lambda *a, **k: Fake())
    p = BedrockProvider("some-model", "us-east-1")
    r = p.complete("sys", [{"role": "user", "content": [{"type": "text", "text": "進度"}]},
                           {"role": "assistant", "content": [{"type": "tool_use", "id": "a", "name": "x", "input": {}}]},
                           {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "a", "content": "{}"}]}], registry.specs("customer"))
    assert r.tool_calls[0].name == "get_case_status" and r.stop_reason == "tool_use"
    assert seen["messages"][2]["content"][0]["toolResult"]["toolUseId"] == "a"
    assert len(seen["toolConfig"]["tools"]) == len(registry.specs("customer"))
