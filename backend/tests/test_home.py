"""首頁 GET /api/home（F-89，鐵律 19）：T-HN-069、T-HN-070。

全站登入（子代理 ①）還沒合併前，用一個小 FastAPI 掛 api_home.router，middleware 把假使用者放進 request.state.user
（跟全站驗證的約定一樣）。期望值一律直接讀 data/ 底下的 JSON 自己算，不借用 home.py 的函式。
"""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from app import api_home
from app.auth.roles import ROLE_POSTERS
from app.home import build_home
from app.llm.gateway import LLMGateway

DATA = Path(__file__).resolve().parents[2] / "data"
USERS = {
    "advisor": {"user_id": "A001", "name": "周理專（虛構）", "role": "advisor", "perm": "member"},
    "wealth_supervisor": {"user_id": "S001", "name": "高主管（虛構）", "role": "wealth_supervisor", "perm": "member"},
    "rm": {"user_id": "RM01", "name": "陳經理（虛構）", "role": "rm", "perm": "member"},
    "credit_reviewer": {"user_id": "CR01", "name": "林審查（虛構）", "role": "credit_reviewer", "perm": "member"},
    "admin": {"user_id": "ADM01", "name": "系統管理員（虛構）", "role": "admin", "perm": "admin"},
}
POSTER_FIELDS = {"key", "kind", "title", "desc", "date", "num", "unit", "cap", "bars", "link"}


def _load(path: str) -> dict:
    return json.loads((DATA / path).read_text(encoding="utf-8"))


def _app() -> FastAPI:
    app = FastAPI()

    @app.middleware("http")
    async def fake_auth(request: Request, call_next):
        role = request.headers.get("x-test-role")
        if role:
            request.state.user = USERS[role]
        return await call_next(request)

    app.include_router(api_home.router)
    return app


@pytest.fixture()
def home_client():
    from app.main import sessions
    sessions.clear()
    with TestClient(_app()) as c:
        yield c
    sessions.clear()


@pytest.fixture()
def gateway_spy(monkeypatch):
    calls: list = []

    def spy(self, *args, **kwargs):
        calls.append(args)
        raise AssertionError("首頁不能呼叫 LLM 閘道（鐵律 19）")
    monkeypatch.setattr(LLMGateway, "complete", spy)
    return calls


def _expected_kyc_need(advisor_id: str) -> int:
    clients = _load("wealth/clients.json")
    as_of = dt.date.fromisoformat(clients["as_of"])
    mine = next(a for a in _load("wealth/advisors.json")["items"] if a["advisor_id"] == advisor_id)["client_ids"]
    n = 0
    for c in clients["items"]:
        if c["customer_id"] in mine and (dt.date.fromisoformat(c["kyc"]["expires_on"]) - as_of).days <= 30:
            n += 1
    return n


def _cases() -> list[dict]:
    return _load("credit/cases.json")["items"]


def _poster(home: dict, key: str) -> dict:
    return next(p for p in home["posters"] if p["key"] == key)


# ---------------------------------------------------------------- T-HN-069
@pytest.mark.parametrize("role", list(USERS))
def test_T_HN_069_posters_follow_role_order(home_client, gateway_spy, role):
    r = home_client.get("/api/home", headers={"x-test-role": role})
    assert r.status_code == 200, r.text
    body = r.json()
    assert set(body) == {"greeting_name", "role", "posters", "todos", "notices"}
    assert body["role"] == role and body["greeting_name"] == USERS[role]["name"]
    assert [p["key"] for p in body["posters"]] == list(ROLE_POSTERS[role])
    assert len(body["posters"]) == 3
    for p in body["posters"]:
        assert set(p) == POSTER_FIELDS
        assert p["title"] and p["link"].startswith("#/")
        assert all(set(b) == {"label", "value", "display"} for b in p["bars"])
    assert len(body["todos"]) <= 5 and all(set(t) == {"title", "sub", "link"} for t in body["todos"])
    assert len(body["notices"]) <= 5
    dates = [n["effective_date"] for n in body["notices"]]
    assert dates == sorted(dates, reverse=True)
    assert gateway_spy == []


def test_T_HN_069_my_clients_counts_kyc_from_as_of(home_client, gateway_spy):
    body = home_client.get("/api/home", headers={"x-test-role": "advisor"}).json()
    p = _poster(body, "my_clients")
    expected = _expected_kyc_need("A001")
    assert p["num"] == expected
    assert p["date"] == _load("wealth/clients.json")["as_of"]
    if expected:
        assert p["link"].startswith("#/wealth?customer=W")
        kyc_todos = [t for t in body["todos"] if "KYC" in t["title"]]
        assert len(kyc_todos) == min(expected, 5)
    assert gateway_spy == []


def test_T_HN_069_my_cases_and_credit_queue_match_case_data(home_client, gateway_spy):
    cases = _cases()
    rm = home_client.get("/api/home", headers={"x-test-role": "rm"}).json()
    expected_active = sum(1 for c in cases if c["rm_id"] == "RM01" and c["status"] not in ("approved", "conditional"))
    assert _poster(rm, "my_cases")["num"] == expected_active
    reviewer = home_client.get("/api/home", headers={"x-test-role": "credit_reviewer"}).json()
    q = _poster(reviewer, "credit_queue")
    expected_pending = sum(1 for c in cases if c["status"] == "pending_review")
    assert q["num"] == expected_pending
    if expected_pending == 0:
        assert q["title"].startswith("目前沒有")  # 算不出東西時那張不消失
    assert gateway_spy == []


def test_T_HN_069_counts_follow_session_reports(gateway_spy):
    """有授信報告／建議書時，狀態以報告為準：送審 2 件 → 待審 2、RM 進行中不變；覆核清單與待辦跟著變。"""
    terms = {"amount": 5_000_000, "approval_level": "分行經理"}
    reports = [SimpleNamespace(kind="credit", case_id=cid, status="pending_review", results={"propose_terms": terms},
                               review={"submitted_at": f"2026-12-04 0{i}:00"}, latest_check={},
                               unanswered_high=lambda: [])
               for i, cid in enumerate(("CR-002", "CR-001"))]
    approved = SimpleNamespace(kind="credit", case_id="CR-004", status="approved", results={}, review={},
                               latest_check={}, unanswered_high=lambda: [])
    proposal = SimpleNamespace(kind="wealth", proposal_id="WP-1", customer_id="W001", client_name="王建民（虛構）",
                               advisor_name="周理專（虛構）", status="pending_review",
                               review={"submitted_at": "2026-12-04 09:00"}, latest_check={"warn_count": 2})
    props = [*reports, approved, proposal]

    reviewer = build_home(USERS["credit_reviewer"], proposals=props)
    q = _poster(reviewer, "credit_queue")
    assert q["num"] == 2
    assert q["link"] == "#/credit?case=CR-002&view=supervisor"   # 最早送審的
    assert [t["title"].split()[0] for t in reviewer["todos"]] == ["CR-002", "CR-001"]

    rm = build_home(USERS["rm"], proposals=props)
    expected_active = sum(1 for c in _cases() if c["rm_id"] == "RM01") - 1   # CR-004 已核准
    assert _poster(rm, "my_cases")["num"] == expected_active

    sup = build_home(USERS["wealth_supervisor"], proposals=props)
    rq = _poster(sup, "review_queue")
    assert rq["num"] == 1 and rq["title"].startswith("王建民（虛構）")
    assert rq["link"] == "#/wealth?customer=W001&view=supervisor"
    assert sup["todos"][0]["sub"].endswith("WARN 2")
    assert _poster(sup, "proposals")["num"] == 1

    admin = build_home(USERS["admin"], proposals=props, accounts=[
        {"user_id": "A001", "name": "周理專（虛構）", "pw_changed_at": None,
         "logins": [{"ts": "2026-12-04T09:00:00", "device": "Mac"}]},
        {"user_id": "ADM01", "name": "系統管理員（虛構）", "pw_changed_at": "2026-12-04T08:00:00", "logins": []},
    ], today="2026-12-04")
    system = _poster(admin, "system")
    assert system["num"] == 1 and system["title"] == "2 個帳號，今天 1 人登入"
    assert admin["todos"][0]["title"] == "1 個帳號還在用預設密碼"
    assert [p["num"] for p in admin["posters"]][1:] == [1, 2]
    assert gateway_spy == []


def test_T_HN_069_flags_count_high_findings(gateway_spy):
    from app.credit.crossval import cross_validate
    from app.credit.store import get_credit_store
    cs = get_credit_store()
    highs = {c["case_id"]: cross_validate(cs, c["case_id"])["high_count"] for c in _cases() if c["rm_id"] == "RM01"}
    p = _poster(build_home(USERS["rm"]), "flags")
    assert p["num"] == sum(highs.values())
    n_cases = sum(1 for v in highs.values() if v)
    assert p["title"] == (f"{n_cases} 件案件有 high 疑點" if n_cases else "目前沒有案件有 high 疑點")
    assert gateway_spy == []


def test_T_HN_069_latest_rules_and_notices_newest_first(gateway_spy):
    from app.kb.search import get_kb
    docs = [d for d in get_kb().documents if "advisor" in d.audience]
    newest = max(d.effective_date for d in docs)
    home = build_home(USERS["advisor"])
    p = _poster(home, "latest_rules")
    assert p["date"] == newest and p["link"].startswith("#/kb?doc=KB-")
    since = (dt.date(2026, 11, 30) - dt.timedelta(days=90)).isoformat()
    assert p["num"] == sum(1 for d in docs if since <= d.effective_date <= "2026-11-30")
    assert home["notices"][0]["effective_date"] == newest
    assert gateway_spy == []


def test_T_HN_069_empty_data_keeps_three_posters(gateway_spy):
    """資料讀不到時，每張海報改成「目前沒有…」、num 0，不會消失。"""
    for role, user in USERS.items():
        home = build_home(user, proposals=[], kb_docs=[], accounts=[], tool_count=0, system={})
        assert [p["key"] for p in home["posters"]] == list(ROLE_POSTERS[role])
        for p in home["posters"]:
            if p["key"] in ("proposals", "review_queue", "credit_queue", "latest_rules", "system"):
                assert p["num"] == 0 and p["title"].startswith("目前沒有"), p
    assert gateway_spy == []


def test_T_HN_069_requires_user(home_client):
    r = home_client.get("/api/home")
    assert r.status_code == 401
    assert r.json() == {"detail": {"detail": "請重新登入。", "code": "unauthorized"}}


# ---------------------------------------------------------------- T-HN-070
def test_T_HN_070_home_works_offline(no_network, home_client, gateway_spy):
    for role in USERS:
        r = home_client.get("/api/home", headers={"x-test-role": role})
        assert r.status_code == 200, r.text
        assert len(r.json()["posters"]) == 3
    assert gateway_spy == []


# ---- F-93 首頁搜尋框（P1）：沿用知識庫檢索、不經模型、找不到就說找不到 ----
def test_F93_home_search_uses_kb_without_llm(no_network, home_client, gateway_spy):
    r = home_client.get("/api/home/search", params={"q": "週轉金"}, headers={"x-test-role": "rm"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "ok" and body["results"]
    row = body["results"][0]
    assert row["id"].startswith(row["doc_id"]) and row["snippet"]
    miss = home_client.get("/api/home/search", params={"q": "黃金存摺"}, headers={"x-test-role": "advisor"}).json()
    assert miss["status"] == "not_found" and miss["results"] == []
    assert home_client.get("/api/home/search", params={"q": "週轉金"}).status_code == 401
