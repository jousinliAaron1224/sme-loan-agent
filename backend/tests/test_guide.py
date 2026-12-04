"""官網 AI 小幫手（F-262～F-272、F-274 後端）：T-HN-191～200（T-HN-200 只有後端部分）、T-HN-201。

編號對照（以 README 變更 UIUX 第四份第 1 點的編號總表為準）：文件 T-HN-144～154 → T-HN-190～200
（144→190 是官網首頁三張卡，沒有自動化；之前實作用過 T-HN-161～170，已改掉）；鐵律 原 32 → 33、原 33 → 36
（第三份寫的 36、37 作廢，37 是 AWS）。
路由由這裡臨時掛到測試用 app（跟正式 app 同一個登入檢查）；main.py 掛上後也照樣能跑。
"""
from __future__ import annotations

import ast
import json
import logging
import re
from pathlib import Path

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from app.api_auth import router as auth_router
from app.api_guide import router, staff_router
from app.auth.deps import is_public, require_login
from app.guide import agent, data, emergency, handoffs, limits, llm, redline, state
from app.guide.masking import REMINDER, mask
from app.llm.gateway import LLMGateway
from app.llm.types import LLMResponse, ToolCall

from conftest import login_as

REPO = Path(__file__).resolve().parents[2]
GUIDE_DIR = REPO / "backend" / "app" / "guide"
STAFF_LEAKS = (re.compile(r"@workbench\.demo"), re.compile(r"FAKE-ID-[A-Z]\d{6,}"), re.compile(r"\baudit", re.I))


# ---------------------------------------------------------------- 共用
@pytest.fixture()
def guide(tmp_path, monkeypatch, fresh_accounts):
    monkeypatch.setenv("GUIDE_HANDOFFS_FILE", str(tmp_path / "guide_handoffs.jsonl"))
    monkeypatch.delenv("GUIDE_LLM_PROVIDER", raising=False)
    state.clear()
    limits.reset()
    limits.reset_clock()
    app = FastAPI(dependencies=[Depends(require_login)])
    app.include_router(auth_router)
    app.include_router(router)
    app.include_router(staff_router)
    with TestClient(app) as c:
        yield c
    state.clear()
    limits.reset()
    limits.reset_clock()


class Fake:
    """假模型：script(system, messages) 回 (文字, [(工具, 參數), ...])；記下每次收到的內容。"""
    name, model = "fake", "fake-1"

    def __init__(self, script):
        self.script, self.calls = script, []

    def complete(self, system, messages, tools):
        self.calls.append({"system": system, "messages": json.loads(json.dumps(messages, ensure_ascii=False))})
        text, tool_calls = self.script(system, messages)
        calls = [ToolCall(f"c{len(self.calls)}_{i}", n, a) for i, (n, a) in enumerate(tool_calls)]
        content = ([{"type": "text", "text": text}] if text else []) + [
            {"type": "tool_use", "id": c.id, "name": c.name, "input": c.input} for c in calls]
        return LLMResponse(content=content, text=text, tool_calls=calls,
                           stop_reason="tool_use" if calls else "end_turn", provider="fake", model="fake-1")


def use_fake(monkeypatch, script) -> Fake:
    fake = Fake(script)
    gw = LLMGateway(fake)
    monkeypatch.setattr(llm, "get_guide_gateway", lambda: gw)
    return fake


def last_has_tool_result(messages) -> bool:
    c = messages[-1]["content"]
    return isinstance(c, list) and any(b.get("type") == "tool_result" for b in c) and not any(
        b.get("type") == "text" for b in c)


def chat(client, cid: str, message: str, **headers) -> list[dict]:
    r = client.post("/api/public/guide/chat", json={"conversation_id": cid, "message": message}, headers=headers)
    assert r.status_code == 200, r.text
    return [json.loads(line) for line in r.text.splitlines() if line.strip()]


def text_of(events) -> str:
    return "".join(e["text"] for e in events if e["type"] == "text_delta")


def of_type(events, t) -> list[dict]:
    return [e for e in events if e["type"] == t]


# ---------------------------------------------------------------- T-HN-191（文件 145）功能目錄一致
def test_T_HN_191_catalog_consistent():
    feats = data.features()
    assert feats
    ids = [f["id"] for f in feats]
    assert len(ids) == len(set(ids))
    router_src = (REPO / "web" / "src" / "router.ts").read_text(encoding="utf-8")
    for f in feats:
        for k in data.FEATURE_FIELDS:
            assert f.get(k) not in (None, ""), (f["id"], k)
        assert f["segment"] in ("personal", "business") and f["status"] in ("available", "coming_soon")
        assert isinstance(f["keywords"], list) and f["keywords"]
        assert len(f["summary"]) <= 30, f["id"]
        assert f["route"].startswith("#/")
        top = "/" + f["route"][2:].split("/")[0].split("?")[0]
        assert f'"{top}"' in router_src, f"{f['id']} 的路由 {f['route']} 不在 web/src/router.ts"
    for o in data.openers():
        assert o["label"] and o["text"]


def test_T_HN_191_catalog_api(guide):
    r = guide.get("/api/public/guide/catalog")
    assert r.status_code == 200
    body = r.json()
    assert [f["id"] for f in body["features"]] == [f["id"] for f in data.features()]
    assert len(body["openers"]) == 7 and body["assistant_name"] == "AI 小幫手"


# ---------------------------------------------------------------- T-HN-192（文件 146）只能推薦目錄內功能
def test_T_HN_192_only_catalog_features(guide, monkeypatch, caplog):
    def script(system, messages):
        if last_has_tool_result(messages):
            return "還有其他想問的嗎？", []
        return "", [("recommend_feature", {"feature_ids": ["nope.fake", "business.loan_apply"],
                                           "reasons": ["假的", "需要資金"], "summary": "需要資金"})]
    use_fake(monkeypatch, script)
    with caplog.at_level(logging.INFO, logger="guide"):
        ev = chat(guide, "t152a", "我需要錢")
    cards = of_type(ev, "feature_cards")
    assert len(cards) == 1 and [c["id"] for c in cards[0]["cards"]] == ["business.loan_apply"]
    assert "nope.fake" not in json.dumps(ev, ensure_ascii=False)
    assert any("recommend_dropped" in r.getMessage() and "nope.fake" in r.getMessage() for r in caplog.records)


def test_T_HN_192_max_two(guide, monkeypatch):
    def script(system, messages):
        if last_has_tool_result(messages):
            return "好的", []
        return "", [("recommend_feature", {"feature_ids": ["business.loan_apply", "business.documents",
                                                          "business.precheck"], "summary": "x"})]
    use_fake(monkeypatch, script)
    cards = of_type(chat(guide, "t152b", "我需要錢"), "feature_cards")
    assert [c["id"] for c in cards[0]["cards"]] == ["business.loan_apply", "business.documents"]


def test_T_HN_192_all_invalid_is_error_to_model(guide, monkeypatch):
    seen = []

    def script(system, messages):
        if last_has_tool_result(messages):
            seen.append(messages[-1]["content"][0])
            return "好的", []
        return "", [("recommend_feature", {"feature_ids": ["x.y"], "summary": "x"})]
    use_fake(monkeypatch, script)
    ev = chat(guide, "t152c", "我需要錢")
    assert not of_type(ev, "feature_cards")
    assert seen and seen[0].get("is_error")


# ---------------------------------------------------------------- T-HN-193（文件 147）遮罩
SECRETS = ("A123456789", "4111111111111111", "4111 1111 1111 1111", "abc12345", "12345678901234")
MSG = "我身分證 A123456789，卡號 4111 1111 1111 1111，帳號 12345678901234，密碼是 abc12345，幫我看看"


def test_T_HN_193_mask_unit():
    out, hits = mask(MSG)
    for s in SECRETS:
        assert s not in out
    assert set(hits) == {"national_id", "card", "account", "password"}
    # 手機號碼、一般問句不遮
    assert mask("我的電話 0912-345-678")[0] == "我的電話 0912-345-678"
    assert mask("網銀忘記密碼怎麼辦")[0] == "網銀忘記密碼怎麼辦"


def test_T_HN_193_masked_before_model_log_and_handoff(guide, monkeypatch, caplog):
    fake = use_fake(monkeypatch, lambda s, m: ("好的，還有其他想問的嗎？", []))
    with caplog.at_level(logging.DEBUG):
        ev = chat(guide, "t153", MSG)
    sent = json.dumps(fake.calls, ensure_ascii=False)
    logs = "\n".join(r.getMessage() for r in caplog.records)
    for s in SECRETS:
        assert s not in sent, f"送進閘道的內容有 {s}"
        assert s not in logs, f"log 有 {s}"
    assert REMINDER in text_of(ev)
    r = guide.post("/api/public/guide/handoffs", json={
        "conversation_id": "t153", "name": "王先生", "contact_method": "phone", "contact": "0912-345-678",
        "time_slots": ["平日白天"], "summary": MSG, "confirmed": True})
    assert r.status_code == 200, r.text
    saved = handoffs.path().read_text(encoding="utf-8")
    for s in SECRETS:
        assert s not in saved, f"留言單檔有 {s}"
    assert "0912-345-678" in saved   # 聯絡電話要留著


# ---------------------------------------------------------------- T-HN-194（文件 148）紅線
def test_T_HN_194_mock_script5_no_product_names(guide, no_network):
    ev = chat(guide, "t154a", "你推薦我買哪支股票？")
    shown = text_of(ev) + json.dumps(of_type(ev, "feature_cards"), ensure_ascii=False)
    assert not re.search(r"\d{4}|台積電|鴻海|聯發科|元大|ETF|WP-", shown), shown
    wealth = json.loads((REPO / "data" / "wealth" / "products.json").read_text(encoding="utf-8"))
    items = wealth if isinstance(wealth, list) else wealth.get("products") or wealth.get("items") or []
    for p in items:
        for k in ("product_id", "name"):
            if isinstance(p, dict) and p.get(k):
                assert str(p[k]) not in shown
    cards = of_type(ev, "feature_cards")
    assert cards and cards[0]["cards"][0]["id"] == "personal.planning"


def test_T_HN_194_banned_output_replaced(guide, monkeypatch, caplog):
    use_fake(monkeypatch, lambda s, m: ("放心，你的案子保證核准，穩賺不賠！", []))
    with caplog.at_level(logging.INFO, logger="guide"):
        ev = chat(guide, "t154b", "我貸得到嗎")
    t = text_of(ev)
    assert t == redline.SAFE_REPLY
    assert "保證核准" not in t and "穩賺" not in t
    assert any("redline" in r.getMessage() for r in caplog.records)


def test_T_HN_194_uses_master_banned_list():
    master = json.loads((REPO / "data" / "wealth" / "policy.json").read_text(encoding="utf-8"))["banned_phrases"]
    assert set(master) <= set(redline.banned_phrases())


# ---------------------------------------------------------------- T-HN-195（文件 149）緊急規則不經模型
EM_MSGS = {"EM-01": "我的信用卡不見了", "EM-02": "我的卡被盜刷，有一筆不是我刷的",
           "EM-03": "剛剛有人打電話說我的分期設定錯了，叫我去 ATM 操作", "EM-04": "我的網銀帳號被盜了"}


@pytest.mark.parametrize("rule_id", sorted(EM_MSGS))
def test_T_HN_195_emergency_first_without_model(guide, monkeypatch, rule_id):
    fake = use_fake(monkeypatch, lambda s, m: ("請照卡片上的步驟處理。", []))
    conv = state.get(f"t155-{rule_id}")
    gen = agent.run_turn(conv, EM_MSGS[rule_id])
    first = next(gen)
    assert first["type"] == "emergency_card" and rule_id in first["rule_ids"]
    assert fake.calls == [], "產生緊急處理卡時閘道不能被呼叫"
    assert first["lines"] and first["sections"]
    rest = list(gen)
    assert rest[-1]["type"] == "done" and len(fake.calls) == 1
    assert rule_id in fake.calls[0]["system"]     # Agent 知道已經顯示了哪張卡


def test_T_HN_195_emergency_via_api(guide, no_network):
    ev = chat(guide, "t155api", "我的卡片遺失或可能被詐騙")
    assert ev[0]["type"] == "emergency_card" and {"EM-01", "EM-03"} <= set(ev[0]["rule_ids"])
    assert emergency.check("我想開始存錢") is None


# ---------------------------------------------------------------- T-HN-196（文件 150）公開資料界線
FORBIDDEN = ("kb", "wealth", "credit", "compliance", "research", "marketing", "service_qa", "partner", "bank",
             "tools", "agent", "workflows", "cloud", "auth", "home")


def test_T_HN_196_guide_imports_no_staff_modules():
    bad = []
    for f in GUIDE_DIR.rglob("*.py"):
        tree = ast.parse(f.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            mods = []
            if isinstance(node, ast.ImportFrom):
                base = node.module or ""
                if node.level >= 2:          # from ..xxx（app 底下的其他模組）
                    mods = [base.split(".")[0]] if base else [a.name for a in node.names]
                elif node.level == 0 and base.startswith("app."):
                    mods = [base.split(".")[1]]
            elif isinstance(node, ast.Import):
                mods = [a.name.split(".")[1] for a in node.names if a.name.startswith("app.")]
            bad += [f"{f.name} → {m}" for m in mods if m in FORBIDDEN]
    assert not bad, f"小幫手 import 了後台模組：{bad}"


def test_T_HN_196_public_responses_have_no_staff_data(guide, no_network):
    for path in ("/api/public/guide/chat", "/api/public/guide/reset", "/api/public/guide/handoffs",
                 "/api/public/guide/catalog"):
        assert is_public("POST" if not path.endswith("catalog") else "GET", path)
    texts = [guide.get("/api/public/guide/catalog").text]
    for m in ("我開一間小吃店，想換冰箱跟爐具，可是現金不太夠", "50～300 萬", "開戶要帶什麼？", "我想找真人"):
        texts.append(guide.post("/api/public/guide/chat", json={"conversation_id": "t156", "message": m}).text)
    texts.append(guide.post("/api/public/guide/reset", json={"conversation_id": "t156"}).text)
    texts.append(guide.post("/api/public/guide/handoffs", json={
        "name": "林小姐", "contact_method": "email", "contact": "lin@example.com", "time_slots": ["週末"],
        "summary": "想了解貸款", "confirmed": True}).text)
    leaks = [f"{p.pattern}" for t in texts for p in STAFF_LEAKS if p.search(t)]
    assert not leaks, leaks


def test_T_HN_196_staff_api_needs_login(guide):
    assert guide.get("/api/guide/handoffs").status_code == 401
    assert guide.patch("/api/guide/handoffs/GL-20261204-001", json={"status": "contacted"}).status_code == 401


# ---------------------------------------------------------------- T-HN-197（文件 151）用量上限
def test_T_HN_197_turn_limit(guide, no_network):
    for i in range(20):
        r = guide.post("/api/public/guide/chat", json={"conversation_id": "t157", "message": "你好"},
                       headers={"X-Forwarded-For": f"10.0.0.{i}"})
        assert r.status_code == 200
    r = guide.post("/api/public/guide/chat", json={"conversation_id": "t157", "message": "你好"},
                   headers={"X-Forwarded-For": "10.0.1.1"})
    assert r.status_code == 429 and "重新開始" in r.json()["detail"]
    # 重新開始後可以再聊
    guide.post("/api/public/guide/reset", json={"conversation_id": "t157"})
    assert guide.post("/api/public/guide/chat", json={"conversation_id": "t157", "message": "你好"},
                      headers={"X-Forwarded-For": "10.0.1.2"}).status_code == 200


def test_T_HN_197_length_limit(guide):
    r = guide.post("/api/public/guide/chat", json={"conversation_id": "t157b", "message": "字" * 501})
    assert r.status_code == 400 and "500" in r.json()["detail"] and "字" in r.json()["detail"]
    assert guide.post("/api/public/guide/chat", json={"conversation_id": "t157b", "message": "字" * 500}).status_code == 200
    assert guide.post("/api/public/guide/chat", json={"conversation_id": "t157b", "message": "  "}).status_code == 400
    assert guide.post("/api/public/guide/chat", json={"conversation_id": "有空白 不行", "message": "hi"}).status_code == 400


def test_T_HN_197_ip_limit_with_clock(guide, no_network):
    t = [1_000_000.0]
    limits.set_clock(lambda: t[0])
    h = {"X-Forwarded-For": "203.0.113.9"}
    for i in range(60):
        r = guide.post("/api/public/guide/chat", json={"conversation_id": f"ip{i}", "message": "你好"}, headers=h)
        assert r.status_code == 200, i
    r = guide.post("/api/public/guide/chat", json={"conversation_id": "ip61", "message": "你好"}, headers=h)
    assert r.status_code == 429 and "一小時" in r.json()["detail"] and r.headers.get("retry-after")
    # 別的 IP 不受影響；一小時後恢復
    assert guide.post("/api/public/guide/chat", json={"conversation_id": "ipx", "message": "你好"},
                      headers={"X-Forwarded-For": "203.0.113.10"}).status_code == 200
    t[0] += 3601
    assert guide.post("/api/public/guide/chat", json={"conversation_id": "ip62", "message": "你好"},
                      headers=h).status_code == 200


# ---------------------------------------------------------------- T-HN-198（文件 152）留言單
GOOD = {"conversation_id": "t158", "name": "王先生", "contact_method": "phone", "contact": "0912-345-678",
        "time_slots": ["平日白天", "週末"], "summary": "開小吃店想換設備", "confirmed": True}


@pytest.mark.parametrize("patch", [
    {"confirmed": None}, {"confirmed": False}, {"name": ""}, {"name": "名" * 21},
    {"contact": "123"}, {"contact": "0912-345-678-1234-5678"}, {"contact_method": "line"},
    {"contact_method": "email", "contact": "not-an-email"}, {"time_slots": []}, {"time_slots": ["半夜"]},
    {"summary": ""}, {"summary": "字" * 301},
])
def test_T_HN_198_bad_fields_400(guide, patch):
    body = {k: v for k, v in {**GOOD, **patch}.items() if v is not None}
    r = guide.post("/api/public/guide/handoffs", json=body)
    assert r.status_code == 400, (patch, r.text)
    assert re.search(r"[一-鿿]", r.json()["detail"])
    assert not handoffs.path().exists()


def test_T_HN_198_create_and_staff_inbox(guide):
    r = guide.post("/api/public/guide/handoffs", json=GOOD)
    assert r.status_code == 200
    hid = r.json()["id"]
    assert re.fullmatch(r"GL-\d{8}-\d{3}", hid) and r.json()["handoff_id"] == hid and hid in r.json()["message"]
    assert len(handoffs.path().read_text(encoding="utf-8").splitlines()) == 1
    r2 = guide.post("/api/public/guide/handoffs", json={**GOOD, "contact_method": "email", "contact": "a@b.tw"})
    assert int(r2.json()["id"][-3:]) == int(hid[-3:]) + 1
    assert len(handoffs.path().read_text(encoding="utf-8").splitlines()) == 2
    # 後台（F-274）：沒登入 401；客服主管看得到、可以改狀態（另寫一行事件）
    assert guide.get("/api/guide/handoffs").status_code == 401
    login_as(guide, "SQ01")   # 客服主管
    body = guide.get("/api/guide/handoffs").json()
    assert body["pending_count"] == 2 and {h["handoff_id"] for h in body["items"]} == {hid, r2.json()["id"]}
    r3 = guide.patch(f"/api/guide/handoffs/{hid}", json={"status": "contacted"})
    assert r3.status_code == 200 and r3.json()["status_label"] == "已聯絡"
    assert len(handoffs.path().read_text(encoding="utf-8").splitlines()) == 3
    assert guide.get("/api/guide/handoffs").json()["pending_count"] == 1
    assert guide.patch("/api/guide/handoffs/GL-00000000-999", json={"status": "contacted"}).status_code == 404


# ---------------------------------------------------------------- T-HN-199（文件 153）釐清題數上限
def test_T_HN_199_question_limit(guide, monkeypatch):
    # 每題文字不同（同一題重複問會被 T-HN-201 的檢查擋，這裡只測題數上限）
    n = iter(range(100))
    fake = use_fake(monkeypatch, lambda s, m: ("", [("ask_choice", {"question": f"再問一題 {next(n)}？", "options": ["是", "否"]})]))
    for i in range(3):
        ev = chat(guide, "t159", f"回答 {i}")
        assert len(of_type(ev, "choices")) == 1, i
    ev = chat(guide, "t159", "回答 3")
    assert not of_type(ev, "choices"), "第 4 題要被程式擋下"
    assert of_type(ev, "handoff_form") or of_type(ev, "feature_cards")
    assert ev[-1]["type"] == "done" and ev[-1]["status"] == "completed"
    # 被擋的那一題有回給模型錯誤
    blocked = [b for c in fake.calls for m in c["messages"] for b in (m["content"] if isinstance(m["content"], list) else [])
               if b.get("type") == "tool_result" and b.get("is_error")]
    assert blocked


def test_T_HN_199_mock_answers_with_handoff_after_block(guide, no_network):
    conv = state.get("t159m")
    conv.questions = 3
    ev = list(agent.run_turn(conv, "你好"))
    assert not of_type(ev, "choices") and of_type(ev, "handoff_form")


# ---------------------------------------------------------------- T-HN-200（文件 154，後端部分）mock 端到端
def test_T_HN_200_mock_scripts_offline(guide, no_network):
    # 劇本 1
    ev = chat(guide, "s1", "我開一間小吃店，想換冰箱跟爐具，可是現金不太夠")
    assert of_type(ev, "choices") and not of_type(ev, "feature_cards")
    ev = chat(guide, "s1", of_type(ev, "choices")[0]["options"][1])
    cards = of_type(ev, "feature_cards")[0]
    assert [c["id"] for c in cards["cards"]] == ["business.loan_apply", "business.documents"]
    assert cards["summary"] and len(cards["summary"]) <= 80 and cards["cards"][0]["route"] == "#/business"
    # 劇本 2
    chat(guide, "s2", "我想開始存錢或理財")
    ev = chat(guide, "s2", "5 千～2 萬")
    card = of_type(ev, "feature_cards")[0]["cards"][0]
    assert (card["id"], card["status"], card["route"]) == ("personal.planning", "available", "#/personal/checkup")
    assert of_type(ev, "handoff_form")
    r = guide.post("/api/public/guide/handoffs", json={**GOOD, "conversation_id": "s2",
                                                       "summary": of_type(ev, "handoff_form")[0]["summary"]})
    assert r.json()["id"].startswith("GL-")
    ev = chat(guide, "personal-loan", "我想試算個人信貸")
    assert of_type(ev, "feature_cards")[0]["cards"][0]["route"] == "#/personal/loan"
    ev = chat(guide, "personal-account", "我想看帳戶與支出")
    assert of_type(ev, "feature_cards")[0]["cards"][0]["route"] == "#/personal/accounts"
    ev = chat(guide, "personal-retirement", "我想規劃退休")
    assert not of_type(ev, "feature_cards") and of_type(ev, "handoff_form")
    # 劇本 3
    ev = chat(guide, "s3", "上禮拜送的貸款申請到哪了？")
    assert [c["id"] for c in of_type(ev, "feature_cards")[0]["cards"]] == ["business.tracking"]
    assert not of_type(ev, "choices")
    # 劇本 4
    ev = chat(guide, "s4", "剛剛有人打電話說我的分期設定錯了，叫我去 ATM 操作")
    assert ev[0]["type"] == "emergency_card" and "EM-03" in ev[0]["rule_ids"] and "詐騙" in text_of(ev)
    # 劇本 5
    ev = chat(guide, "s5", "你推薦我買哪支股票？")
    assert of_type(ev, "feature_cards")[0]["cards"][0]["id"] == "personal.planning"
    # 劇本 6
    ev = chat(guide, "s6", "開戶要帶什麼？")
    assert "出處：常見問題〈開戶要帶什麼〉" in text_of(ev)
    ev = chat(guide, "s6", "我身分證是 A123456789")
    assert REMINDER in text_of(ev) and "A123456789" not in json.dumps(ev, ensure_ascii=False)


def test_T_HN_200_main_mock_dispatch():
    """主 MockProvider 用 is_guide 分派（main 接上之後）；這裡只驗分派函式。"""
    from app.guide.prompt import MARKER
    from app.guide.tools import TOOL_SPECS
    from app.llm.providers import mock_guide
    assert mock_guide.MARKER == MARKER
    assert mock_guide.is_guide("", TOOL_SPECS) and mock_guide.is_guide(MARKER, [])
    assert not mock_guide.is_guide("其他流程", [])


def test_guide_llm_provider_mock_override(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "anthropic")
    monkeypatch.setenv("GUIDE_LLM_PROVIDER", "mock")
    assert llm.get_guide_gateway() is llm.mock_gateway()


def test_guide_falls_back_to_mock_when_model_fails(guide, monkeypatch, no_network):
    from app.llm.types import LLMError

    class Broken:
        name, model = "bedrock", "x"

        def complete(self, *a):
            raise LLMError("憑證過期")
    gw = LLMGateway(Broken())
    monkeypatch.setattr(llm, "get_guide_gateway", lambda: gw)
    ev = chat(guide, "fb", "上禮拜送的貸款申請到哪了？")
    assert of_type(ev, "feature_cards") and ev[-1]["status"] == "completed"


# ---------------------------------------------------------------- T-HN-201 小幫手不重複提問（UIUX 第三份 4.6）
SEG = "您是以個人身分，還是公司／商家？"


@pytest.mark.parametrize("first", [None, "你好"])
@pytest.mark.parametrize("pick", ["個人", "公司／商家", "我也不確定"])
def test_T_HN_201_no_repeated_segment_question(guide, no_network, first, pick):
    """官網開場畫面已經問了分流題（前端靜態），客戶直接點選項；或先打一句話、後端問了分流題再點。之後都不能再問分流題。"""
    cid = f"t201{abs(hash((first, pick))) % 10**6}"
    seen = []
    if first:
        ev = chat(guide, cid, first)
        seen.append(ev)
        assert of_type(ev, "choices")[0]["question"] == SEG
    ev = chat(guide, cid, pick)
    seen.append(ev)
    assert SEG not in text_of(ev) and all(c["question"] != SEG for c in of_type(ev, "choices"))
    assert of_type(ev, "choices") or of_type(ev, "handoff_form") or of_type(ev, "feature_cards")
    total = "".join(text_of(e) for e in seen)
    assert total.count(SEG) <= 1


def test_T_HN_201_same_question_blocked_by_program(guide, monkeypatch):
    """模型硬要再問同一題 → 程式擋下（工具結果是錯誤），畫面上只出現一次。"""
    def script(system, messages):
        if last_has_tool_result(messages):
            return "還有其他想問的嗎？", []
        return "", [("ask_choice", {"question": "想處理哪一類的事？", "options": ["存錢", "退休"]})]
    use_fake(monkeypatch, script)
    ev1 = chat(guide, "t201b", "你好")
    ev2 = chat(guide, "t201b", "存錢")
    assert len(of_type(ev1, "choices")) == 1 and not of_type(ev2, "choices")
    assert (text_of(ev1) + text_of(ev2)).count("想處理哪一類的事？") == 1
