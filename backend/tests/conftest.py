"""測試共用設定：一律用 mock provider，每個測試都拿到乾淨的資料與 session。"""
from __future__ import annotations

import os
import tempfile
import socket

import pytest

os.environ["LLM_PROVIDER"] = "mock"
os.environ["AUDIT_LOG"] = os.path.join(tempfile.gettempdir(), "banking-agent-test-audit.jsonl")  # 測試不寫進 repo
# 帳號系統（F-82～F-88）：帳號檔、帳號稽核、token 密鑰都放暫存資料夾，不寫進 repo 的 data/runtime/
_AUTH_TMP = tempfile.mkdtemp(prefix="banking-agent-test-auth-")
os.environ["ACCOUNTS_FILE"] = os.path.join(_AUTH_TMP, "accounts.json")
os.environ["AUTH_AUDIT_LOG"] = os.path.join(_AUTH_TMP, "auth_audit.jsonl")
os.environ["AUTH_SECRET_FILE"] = os.path.join(_AUTH_TMP, "auth_secret")
os.environ.pop("AUTH_SECRET", None)

from fastapi.testclient import TestClient  # noqa: E402

from app.auth import audit as auth_audit, clock as auth_clock, lockout as auth_lockout, store as auth_store  # noqa: E402
from app.auth.passwords import DEFAULT_PASSWORD  # noqa: E402
from app.llm.gateway import reset_gateway  # noqa: E402
from app.main import app, sessions, store  # noqa: E402

ADMIN_ID = "ADM01"
_seed_bytes: bytes | None = None      # 第一次建好的示範帳號檔（scrypt 很慢，只算一次，之後每個測試直接複製）
_admin_token: str | None = None       # token 無狀態：同一個密鑰下管理員 token 可以重複用


def reset_accounts() -> None:
    """每個測試的帳號狀態都乾淨：示範帳號、沒有稽核、沒有鎖定、真的時鐘。"""
    global _seed_bytes
    auth_clock.reset_clock()
    auth_lockout.reset_all()
    accounts = auth_store.accounts_path()
    accounts.unlink(missing_ok=True)
    auth_audit.audit_path().unlink(missing_ok=True)
    if _seed_bytes is None:
        auth_store.reload()               # 沒有帳號檔 → 依 data/auth/demo_accounts.json 建立
        _seed_bytes = accounts.read_bytes()
    else:
        accounts.write_bytes(_seed_bytes)
        auth_store.reload()


def login_as(client, user_id: str, password: str = DEFAULT_PASSWORD, remember: bool = False,
             device: str = "pytest") -> dict:
    """用某個帳號登入，把 token 設成這個 client 的預設標頭；回傳登入結果 {token, expires_at, user}。"""
    email = auth_store.get(user_id)["email"]
    r = client.post("/api/auth/login", json={"email": email, "password": password,
                                             "remember": remember, "device": device})
    assert r.status_code == 200, r.text
    data = r.json()
    client.headers["Authorization"] = f"Bearer {data['token']}"
    return data


@pytest.fixture()
def fresh_accounts():
    reset_accounts()
    yield
    auth_clock.reset_clock()


@pytest.fixture()
def client(fresh_accounts):
    """已用管理員登入的 client（既有 T-HN-001～057 不用改）。"""
    global _admin_token
    reset_gateway()
    store.reload()
    sessions.clear()
    with TestClient(app) as c:
        if _admin_token is None:
            _admin_token = login_as(c, ADMIN_ID)["token"]
        c.headers["Authorization"] = f"Bearer {_admin_token}"
        yield c


@pytest.fixture()
def anon_client(fresh_accounts):
    """沒登入的 client（T-HN-058 等）。"""
    with TestClient(app) as c:
        yield c


@pytest.fixture()
def no_network(monkeypatch):
    """斷網：任何對外連線都會失敗（TestClient 走記憶體，不受影響）。"""
    def blocked(*args, **kwargs):
        raise OSError("測試中禁止網路連線")
    monkeypatch.setattr(socket.socket, "connect", blocked)
    monkeypatch.setattr(socket, "create_connection", blocked)
    monkeypatch.setattr(socket, "getaddrinfo", blocked)


def events_of(response) -> list[dict]:
    import json
    assert response.status_code == 200, response.text
    return [json.loads(line) for line in response.text.splitlines() if line.strip()]


def new_session(client, customer_id: str = "P001", workflow_id: str | None = None) -> str:
    body = {"customer_id": customer_id, **({"workflow_id": workflow_id} if workflow_id else {})}
    return client.post("/api/sessions", json=body).json()["session_id"]


def wealth_session(client, customer_id: str = "W001") -> str:
    """流程 B（理專工作台）的 session；知識庫問答在這個流程。"""
    return new_session(client, customer_id, "wealth_proposal")
