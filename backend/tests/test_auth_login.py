"""帳號系統：T-HN-058 未登入一律擋下、T-HN-059 示範帳號登入、T-HN-060 登入鎖定、T-HN-061 token 竄改與過期、
T-HN-068 登入紀錄（F-82～F-84，鐵律 17）。"""
from __future__ import annotations

import re

from fastapi import Request

from app.auth import clock, tokens
from app.auth.deps import is_public
from app.auth.passwords import DEFAULT_PASSWORD
from app.main import app
from conftest import login_as


# README 14.3.1、14.3.2
EXPECTED = {
    "A001": ("advisor@workbench.demo", "advisor", "member", "理專", "財富管理部", ["wealth", "kb", "account"], "advisor"),
    "S001": ("supervisor@workbench.demo", "wealth_supervisor", "member", "財管主管", "財富管理部",
             ["wealth", "kb", "account"], "supervisor"),
    "RM01": ("rm@workbench.demo", "rm", "member", "企金 RM", "企業金融部", ["credit", "kb", "account"], "advisor"),
    "CR01": ("reviewer@workbench.demo", "credit_reviewer", "member", "審查部", "授信審查部",
             ["credit", "kb", "account"], "supervisor"),
    # 流程 C 法遵檢核（README 第 15 節）
    "CP01": ("compliance@workbench.demo", "compliance_officer", "member", "法遵專員", "法令遵循處",
             ["compliance", "kb", "account"], "advisor"),
    "CP02": ("compliance-head@workbench.demo", "compliance_head", "member", "法遵主管", "法令遵循處",
             ["compliance", "kb", "account"], "supervisor"),
    # 流程 D、E、F（README 第 16～18 節）
    "MK01": ("marketing@workbench.demo", "marketing_planner", "member", "行銷企劃", "行銷企劃部",
             ["marketing", "kb", "account"], "advisor"),
    "MK02": ("marketing-head@workbench.demo", "marketing_head", "member", "行銷主管", "行銷企劃部",
             ["marketing", "kb", "account"], "supervisor"),
    "RS01": ("research@workbench.demo", "researcher", "member", "投資研究員", "財富管理部投資研究科",
             ["research", "kb", "account"], "advisor"),
    "RS02": ("research-head@workbench.demo", "research_head", "member", "研究主管", "財富管理部投資研究科",
             ["research", "kb", "account"], "supervisor"),
    "SQ01": ("service-qa@workbench.demo", "service_supervisor", "member", "客服主管", "客服中心",
             ["service_qa", "kb", "account"], "supervisor"),
    "ADM01": ("admin@workbench.demo", "admin", "admin", "系統管理員", "資訊處",
              ["wealth", "credit", "compliance", "marketing", "research", "service_qa", "kb", "account", "admin", "retail"],
              "advisor"),
}


def _walk(routes):
    """app.routes 攤平：新版 FastAPI 的 include_router 會包成 _IncludedRouter（用 effective_route_contexts 展開）。"""
    for r in routes:
        if hasattr(r, "effective_route_contexts"):
            yield from r.effective_route_contexts()
        else:
            yield r


def api_routes() -> list[tuple[str, str]]:
    out = set()
    for r in _walk(app.routes):
        path, methods = getattr(r, "path", ""), getattr(r, "methods", None) or set()
        if path.startswith("/api/"):
            out |= {(m, path) for m in methods if m != "HEAD"}
    return sorted(out)


def login(c, email: str, password: str, **extra):
    return c.post("/api/auth/login", json={"email": email, "password": password, **extra})


class FakeClock:
    def __init__(self, t: float = 1_800_000_000.0):
        self.t = t

    def __call__(self) -> float:
        return self.t


# ---------------------------------------------------------------- T-HN-058
def test_T_HN_058_every_api_requires_login(anon_client):
    routes = api_routes()
    assert len(routes) > 30 and ("GET", "/api/me") in routes and ("POST", "/api/sessions") in routes
    bad = []
    for method, path in routes:
        if is_public(method, path):  # 公開 API 白名單（鐵律 30、F-229；企業端 /api/partner/ 見 T-HN-127）
            continue
        r = anon_client.request(method, re.sub(r"\{[^}]+\}", "x", path))
        body = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
        if r.status_code != 401 or body.get("detail", {}).get("code") != "unauthorized":
            bad.append(f"{method} {path} → {r.status_code}")
    assert not bad, f"沒登入也能用：{bad}"
    r = anon_client.get("/api/me")
    assert r.json()["detail"] == {"detail": "請重新登入。", "code": "unauthorized"}


def test_T_HN_058_public_routes_and_bad_headers(anon_client):
    assert anon_client.get("/api/health").status_code == 200
    assert login(anon_client, "nobody@workbench.demo", "x").status_code == 401   # 不用 token 也到得了登入
    for header in ("Bearer", "Bearer ", "Bearer abc", "Basic abc", "v1.a.b"):
        assert anon_client.get("/api/me", headers={"Authorization": header}).status_code == 401, header


def test_T_HN_058_access_token_query_only_for_uploads(anon_client):
    token = login(anon_client, "advisor@workbench.demo", DEFAULT_PASSWORD).json()["token"]
    # GET /api/uploads/{id} 接受 ?access_token=（<audio> 不能帶標頭）：通過驗證 → 404 找不到檔案
    assert anon_client.get(f"/api/uploads/nope?access_token={token}").status_code == 404
    assert anon_client.get("/api/uploads/nope?access_token=v1.bad.sig").status_code == 401
    assert anon_client.get("/api/uploads/nope").status_code == 401
    # 其他 API 不接受 query token
    assert anon_client.get(f"/api/me?access_token={token}").status_code == 401
    assert anon_client.get(f"/api/customers?access_token={token}").status_code == 401


# ---------------------------------------------------------------- T-HN-059
def test_T_HN_059_demo_accounts_login(anon_client):
    for user_id, (email, role, perm, role_name, dept, modules, view) in EXPECTED.items():
        r = login(anon_client, email.upper(), DEFAULT_PASSWORD, remember=False, device="Chrome・macOS")
        assert r.status_code == 200, r.text
        data = r.json()
        assert set(data) == {"token", "expires_at", "user"} and data["token"].startswith("v1.")
        assert data["expires_at"].endswith("Z")
        me = anon_client.get("/api/me", headers={"Authorization": f"Bearer {data['token']}"}).json()
        for got in (data["user"], me):
            assert "pw" not in got
            assert got["user_id"] == user_id and got["email"] == email
            assert (got["role"], got["perm"], got["role_name"], got["dept"]) == (role, perm, role_name, dept)
            assert got["modules"] == modules and got["view"] == view
            assert got["pw_changed_at"] is None and got["logins"][0]["device"] == "Chrome・macOS"
            assert {"name", "contact_email", "ext", "title", "avatar_color"} <= set(got)


def test_T_HN_059_users_roster_has_no_email(client):
    rows = client.get("/api/users").json()
    assert [r["user_id"] for r in rows] == list(EXPECTED)
    assert all(set(r) == {"user_id", "name", "role", "avatar_color"} for r in rows)


def test_T_HN_059_request_state_user_contract(anon_client):
    """約定：通過驗證後 request.state.user 是 dict（不含 pw、含 logins）。"""
    seen = {}

    @app.get("/api/_test_state_user")
    def _probe(request: Request) -> dict:
        seen.update(request.state.user)
        return {}
    app.router.routes.insert(0, app.router.routes.pop())   # 排在前端靜態檔（mount "/"）前面
    try:
        login_as(anon_client, "RM01")
        assert anon_client.get("/api/_test_state_user").status_code == 200
    finally:
        app.router.routes[:] = [r for r in app.router.routes if getattr(r, "path", "") != "/api/_test_state_user"]
    assert seen["user_id"] == "RM01" and seen["role"] == "rm" and "pw" not in seen and seen["logins"]


# ---------------------------------------------------------------- T-HN-060
def test_T_HN_060_lockout_after_5_failures(anon_client):
    fake = FakeClock()
    clock.set_clock(fake)
    email = "advisor@workbench.demo"
    for left in (4, 3, 2, 1):
        r = login(anon_client, email, "wrong-pass1")
        assert r.status_code == 401
        assert r.json()["detail"] == {"detail": f"Email 或密碼不正確，還可以再試 {left} 次。", "code": "invalid_login"}
    r = login(anon_client, email, "wrong-pass1")   # 第 5 次
    assert r.status_code == 429
    d = r.json()["detail"]
    assert d["code"] == "locked" and d["retry_after"] == 30 and d["detail"] == "密碼錯誤次數過多，請 30 秒後再試。"
    fake.t += 10
    r = login(anon_client, email, DEFAULT_PASSWORD)   # 鎖定中，密碼對也不行
    assert r.status_code == 429 and r.json()["detail"]["retry_after"] == 20
    assert login(anon_client, "rm@workbench.demo", DEFAULT_PASSWORD).status_code == 200   # 只鎖這個 Email
    fake.t += 20
    assert login(anon_client, email, DEFAULT_PASSWORD).status_code == 200   # 30 秒後可以再登入


def test_T_HN_060_success_resets_counter(anon_client):
    clock.set_clock(FakeClock())
    email = "rm@workbench.demo"
    for _ in range(4):
        assert login(anon_client, email, "wrong-pass1").status_code == 401
    assert login(anon_client, email, DEFAULT_PASSWORD).status_code == 200
    for left in (4, 3, 2, 1):
        r = login(anon_client, email, "wrong-pass1")
        assert r.status_code == 401 and f"還可以再試 {left} 次" in r.json()["detail"]["detail"]


def test_T_HN_060_unknown_email_same_message(anon_client):
    a = login(anon_client, "ghost@workbench.demo", "wrong-pass1")
    b = login(anon_client, "advisor@workbench.demo", "wrong-pass1")
    assert a.status_code == b.status_code == 401
    assert a.json() == b.json()
    r = anon_client.post("/api/auth/login", json={"email": "", "password": ""})
    assert r.status_code == 400 and r.json()["detail"]["code"] == "bad_request"


# ---------------------------------------------------------------- T-HN-061
def _me(c, token: str) -> int:
    return c.get("/api/me", headers={"Authorization": f"Bearer {token}"}).status_code


def test_T_HN_061_tampered_tokens_rejected(anon_client):
    token = login(anon_client, "advisor@workbench.demo", DEFAULT_PASSWORD).json()["token"]
    assert _me(anon_client, token) == 200
    v, p, sig = token.split(".")
    flip = lambda s, i: s[:i] + ("A" if s[i] != "A" else "B") + s[i + 1:]  # noqa: E731
    for i in (0, len(p) // 2, len(p) - 1):
        assert _me(anon_client, f"{v}.{flip(p, i)}.{sig}") == 401
    assert _me(anon_client, f"{v}.{p}.{flip(sig, 0)}") == 401
    assert _me(anon_client, f"v2.{p}.{sig}") == 401
    assert _me(anon_client, f"{v}.{p}") == 401
    # 改 payload 冒充管理員（簽章對不上）
    forged = tokens._b64u(b'{"u":"ADM01","exp":99999999999999}')
    assert _me(anon_client, f"v1.{forged}.{sig}") == 401


def test_T_HN_061_other_secret_rejected(anon_client):
    exp = clock.now_ms() + 3_600_000
    assert _me(anon_client, tokens.sign({"u": "ADM01", "exp": exp}, key="another-secret")) == 401
    assert _me(anon_client, tokens.sign({"u": "ADM01", "exp": exp})) == 200   # 對照：同一個密鑰就可以
    assert _me(anon_client, tokens.sign({"u": "NOBODY", "exp": exp})) == 401   # 帳號不存在


def test_T_HN_061_expiry(anon_client):
    fake = FakeClock()
    clock.set_clock(fake)
    short = login(anon_client, "advisor@workbench.demo", DEFAULT_PASSWORD).json()
    long_ = login(anon_client, "advisor@workbench.demo", DEFAULT_PASSWORD, remember=True).json()
    # F-258（T-HN-188）改成一般 7 天、記住我 30 天
    fake.t += 7 * 24 * 3600 - 1
    assert _me(anon_client, short["token"]) == 200
    fake.t += 2
    assert _me(anon_client, short["token"]) == 401           # 一般 7 天
    assert _me(anon_client, long_["token"]) == 200           # 記住我 30 天
    fake.t += 23 * 24 * 3600
    assert _me(anon_client, long_["token"]) == 401


def test_T_HN_188_token_days_and_restart(anon_client, monkeypatch):
    """T-HN-188：到期＝簽發＋7 天／記住我＋30 天；同一個 AUTH_SECRET 重新啟動（清快取）後舊 token 照樣有效。"""
    fake = FakeClock()
    clock.set_clock(fake)
    t0 = clock.now_ms()
    _, exp = tokens.issue("ADM01")
    _, exp_r = tokens.issue("ADM01", remember=True)
    assert exp - t0 == 7 * 24 * 3600 * 1000
    assert exp_r - t0 == 30 * 24 * 3600 * 1000
    monkeypatch.setenv("AUTH_SECRET", "fixed-secret-for-test")
    token = login(anon_client, "advisor@workbench.demo", DEFAULT_PASSWORD).json()["token"]
    tokens._cache.clear()   # 模擬重啟／容器重建：記憶體裡的密鑰沒了，只剩 .env 的 AUTH_SECRET
    monkeypatch.setenv("AUTH_SECRET_FILE", "/nonexistent-dir-for-test/auth_secret")
    assert _me(anon_client, token) == 200


def test_T_HN_061_env_secret_overrides(anon_client, monkeypatch):
    token = login(anon_client, "advisor@workbench.demo", DEFAULT_PASSWORD).json()["token"]
    monkeypatch.setenv("AUTH_SECRET", "rotated-secret-for-test")
    assert _me(anon_client, token) == 401   # 換了密鑰，舊 token 失效
    monkeypatch.delenv("AUTH_SECRET")
    assert _me(anon_client, token) == 200


# ---------------------------------------------------------------- T-HN-068
def test_T_HN_068_keeps_last_10_logins(anon_client):
    fake = FakeClock()
    clock.set_clock(fake)
    for i in range(12):
        fake.t += 60
        login_as(anon_client, "S001", device=f"裝置{i}")
    rows = anon_client.get("/api/me/logins").json()
    assert len(rows) == 10
    assert [r["device"] for r in rows] == [f"裝置{i}" for i in range(11, 1, -1)]   # 新的在前
    assert all(r["ts"] and r["device"] for r in rows)
    assert rows[0]["ts"] > rows[-1]["ts"]
    assert anon_client.get("/api/me").json()["logins"] == rows
    # 沒給裝置 → 「未知裝置」；太長截到 60 字
    login(anon_client, "supervisor@workbench.demo", DEFAULT_PASSWORD)
    login(anon_client, "supervisor@workbench.demo", DEFAULT_PASSWORD, device="x" * 100)
    rows = anon_client.get("/api/me/logins").json()
    assert rows[0]["device"] == "x" * 60 and rows[1]["device"] == "未知裝置" and len(rows) == 10
