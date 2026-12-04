"""帳號系統：T-HN-062 改密碼、T-HN-063 個人資料、T-HN-064 帳號管理、T-HN-067 帳號持久與重置（F-82、F-87、F-88）。"""
from __future__ import annotations

import ast
import importlib
import json
from pathlib import Path

from app.auth import audit, store
from app.auth.passwords import DEFAULT_PASSWORD
from conftest import login_as

NEW_PW = "Workbench2027"


def login(c, email: str, password: str):
    return c.post("/api/auth/login", json={"email": email, "password": password})


def audit_lines() -> list[dict]:
    p = audit.audit_path()
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines()] if p.exists() else []


def code_of(r) -> str:
    return r.json()["detail"]["code"]


# ---------------------------------------------------------------- T-HN-062
def test_T_HN_062_change_password_rules(anon_client):
    login_as(anon_client, "A001")
    url = "/api/me/password"
    cases = [
        ({"current_password": "wrong-pass1", "new_password": NEW_PW}, "wrong_password", "目前密碼不正確。"),
        ({"current_password": DEFAULT_PASSWORD, "new_password": "ab12"}, "weak_password", "新密碼需要至少 8 個字。"),
        ({"current_password": DEFAULT_PASSWORD, "new_password": "abcdefghij"}, "weak_password", "新密碼需要包含英文和數字。"),
        ({"current_password": DEFAULT_PASSWORD, "new_password": "1234567890"}, "weak_password", "新密碼需要包含英文和數字。"),
        ({"current_password": DEFAULT_PASSWORD, "new_password": DEFAULT_PASSWORD}, "same_password", "新密碼不能和目前密碼相同。"),
    ]
    for body, code, msg in cases:
        r = anon_client.post(url, json=body)
        assert r.status_code == 400, body
        assert r.json()["detail"] == {"detail": msg, "code": code}
    r = anon_client.post(url, json={"current_password": DEFAULT_PASSWORD, "new_password": NEW_PW})
    assert r.status_code == 200 and r.json()["ok"] is True and r.json()["pw_changed_at"]
    assert anon_client.get("/api/me").json()["pw_changed_at"]
    assert store.get("A001")["pw_changed_at"]
    assert login(anon_client, "advisor@workbench.demo", DEFAULT_PASSWORD).status_code == 401
    assert login(anon_client, "advisor@workbench.demo", NEW_PW).status_code == 200


# ---------------------------------------------------------------- T-HN-063
def test_T_HN_063_profile_update(anon_client):
    login_as(anon_client, "A001")
    patch = {"name": "周小理（虛構）", "title": "資深理財專員", "contact_email": "zhou@workbench.demo",
             "ext": "1234", "avatar_color": "#2F5D8A"}
    r = anon_client.patch("/api/me", json=patch)
    assert r.status_code == 200, r.text
    me = anon_client.get("/api/me").json()
    assert {k: me[k] for k in patch} == patch and "pw" not in r.json()
    assert me["role"] == "advisor" and me["modules"] == ["wealth", "kb", "account"]
    # 可以清空選填欄位
    assert anon_client.patch("/api/me", json={"title": "", "ext": "", "contact_email": ""}).status_code == 200


def test_T_HN_063_profile_validation(anon_client):
    login_as(anon_client, "A001")
    bad = [
        ({"name": ""}, "請輸入姓名。"),
        ({"name": "名" * 21}, "姓名最多 20 個字。"),
        ({"contact_email": "not-an-email"}, "Email 格式不正確。"),
        ({"ext": "12a"}, "分機只能是 1–6 位數字。"),
        ({"ext": "1234567"}, "分機只能是 1–6 位數字。"),
        ({"title": "職" * 31}, "職稱最多 30 個字。"),
        ({"avatar_color": "#000000"}, "頭像顏色不在可選的清單內。"),
        ({"email": "x@workbench.demo"}, "不能修改「email」。"),
        ({"pw_changed_at": None}, "不能修改「pw_changed_at」。"),
    ]
    for body, msg in bad:
        r = anon_client.patch("/api/me", json=body)
        assert r.status_code == 400, body
        assert r.json()["detail"] == {"detail": msg, "code": "bad_request"}
    for body in ({"role": "admin"}, {"perm": "admin"}, {"name": "x", "role": "rm"}):
        r = anon_client.patch("/api/me", json=body)
        assert r.status_code == 403 and code_of(r) == "forbidden"
        assert r.json()["detail"]["detail"] == "這個操作需要「管理員」權限。"
    me = anon_client.get("/api/me").json()
    assert (me["name"], me["role"], me["perm"]) == ("周理專（虛構）", "advisor", "member")


# ---------------------------------------------------------------- T-HN-064
def test_T_HN_064_admin_api_forbidden_for_members(anon_client):
    login_as(anon_client, "S001")
    for method, url in (("GET", "/api/admin/users"), ("PATCH", "/api/admin/users/A001"),
                        ("POST", "/api/admin/users/A001/reset-password"), ("GET", "/api/admin/audit"),
                        ("PATCH", "/api/admin/users/NOBODY")):
        r = anon_client.request(method, url, json={"role": "admin"} if method == "PATCH" else None)
        assert r.status_code == 403, url
        assert r.json()["detail"] == {"detail": "這個操作需要「管理員」權限。", "code": "forbidden"}
    assert store.get("A001")["role"] == "advisor"
    assert audit_lines() == []


def test_T_HN_064_admin_manages_users(client, anon_client):
    rows = client.get("/api/admin/users").json()
    assert [r["user_id"] for r in rows] == ["A001", "S001", "RM01", "CR01", "CP01", "CP02", "MK01", "MK02", "RS01", "RS02", "SQ01", "ADM01"]
    assert all("pw" not in r and r["default_password"] is True and "last_login" in r for r in rows)

    # 改角色 → 那個人重新登入後是新角色
    r = client.patch("/api/admin/users/A001", json={"role": "rm"})
    assert r.status_code == 200 and r.json()["role"] == "rm" and "pw" not in r.json()
    assert len(audit_lines()) == 1
    login_as(anon_client, "A001")
    me = anon_client.get("/api/me").json()
    assert me["role"] == "rm" and me["modules"] == ["credit", "kb", "account"]

    # 改姓名＋權限：各寫一行
    r = client.patch("/api/admin/users/S001", json={"name": "高協理（虛構）", "perm": "admin"})
    assert r.status_code == 200 and r.json()["perm"] == "admin"
    assert len(audit_lines()) == 3
    assert client.patch("/api/admin/users/S001", json={"role": "nope"}).status_code == 400
    assert client.patch("/api/admin/users/NOBODY", json={"name": "x"}).json()["detail"]["code"] == "not_found"

    # 重設密碼：先讓 A001 改過密碼，再重設 → 預設密碼可登入、pw_changed_at 是 null
    anon_client.post("/api/me/password", json={"current_password": DEFAULT_PASSWORD, "new_password": NEW_PW})
    assert store.get("A001")["pw_changed_at"]
    r = client.post("/api/admin/users/A001/reset-password")
    assert r.status_code == 200 and r.json()["pw_changed_at"] is None and r.json()["default_password"] is True
    assert len(audit_lines()) == 4
    assert login(anon_client, "advisor@workbench.demo", DEFAULT_PASSWORD).status_code == 200
    assert login(anon_client, "advisor@workbench.demo", NEW_PW).status_code == 401

    lines = audit_lines()
    assert [x["action"] for x in lines] == ["change_role", "change_name", "change_perm", "reset_password"]
    assert all(x["actor"] == "ADM01" and x["actor_name"] and x["ts"] for x in lines)
    assert lines[0]["target"] == "A001" and (lines[0]["before"], lines[0]["after"]) == ("advisor", "rm")
    feed = client.get("/api/admin/audit").json()
    assert [x["action"] for x in feed] == ["reset_password", "change_perm", "change_name", "change_role"]   # 新的在前


def test_T_HN_064_last_admin(client):
    r = client.patch("/api/admin/users/ADM01", json={"perm": "member"})
    assert r.status_code == 409
    assert r.json()["detail"] == {"detail": "至少要保留一位管理員。", "code": "last_admin"}
    assert store.get("ADM01")["perm"] == "admin" and audit_lines() == []
    # 多一位管理員之後，就可以把原本那位降級
    assert client.patch("/api/admin/users/CR01", json={"perm": "admin"}).status_code == 200
    assert client.patch("/api/admin/users/ADM01", json={"perm": "member"}).status_code == 200
    # 原本的管理員降級後就沒有管理權限了；現在唯一的管理員 CR01 也不能把自己降級
    assert client.get("/api/admin/users").status_code == 403
    login_as(client, "CR01")
    assert client.patch("/api/admin/users/CR01", json={"perm": "member"}).status_code == 409


def test_T_HN_064_audit_has_no_update_or_delete():
    tree = ast.parse(Path(audit.__file__).read_text(encoding="utf-8"))
    names = {n.name for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
    assert names == {"audit_path", "append", "entries"}
    assert not any(w in n for n in names for w in ("delete", "remove", "update", "clear", "edit", "pop", "write"))


# ---------------------------------------------------------------- T-HN-067
def test_T_HN_067_persist_across_restart(anon_client):
    login_as(anon_client, "RM01")
    assert anon_client.post("/api/me/password",
                            json={"current_password": DEFAULT_PASSWORD, "new_password": NEW_PW}).status_code == 200
    importlib.reload(store)   # 模擬重啟：模組重新載入、從帳號檔讀回
    assert login(anon_client, "rm@workbench.demo", NEW_PW).status_code == 200
    assert login(anon_client, "rm@workbench.demo", DEFAULT_PASSWORD).status_code == 401
    saved = json.loads(store.accounts_path().read_text(encoding="utf-8"))
    assert next(u for u in saved["items"] if u["user_id"] == "RM01")["pw_changed_at"]


def test_T_HN_067_reset_demo_keeps_accounts(client, anon_client):
    login_as(anon_client, "CR01")
    anon_client.post("/api/me/password", json={"current_password": DEFAULT_PASSWORD, "new_password": NEW_PW})
    client.patch("/api/admin/users/A001", json={"name": "周改名（虛構）"})
    before = store.accounts_path().read_bytes()
    assert client.post("/api/reset").status_code == 200   # 重置 Demo
    assert store.accounts_path().read_bytes() == before
    assert login(anon_client, "reviewer@workbench.demo", NEW_PW).status_code == 200
    assert store.get("A001")["name"] == "周改名（虛構）"


def test_T_HN_067_seed_when_file_missing(anon_client):
    path = store.accounts_path()
    path.unlink()
    store.reload()
    assert path.is_file()
    demo = json.loads((store.DEMO_ACCOUNTS).read_text(encoding="utf-8"))["items"]
    assert "pw" not in json.dumps(demo) and "scrypt" not in json.dumps(demo)   # 進 git 的檔不含密碼
    saved = json.loads(path.read_text(encoding="utf-8"))["items"]
    assert [u["user_id"] for u in saved] == [d["user_id"] for d in demo] == ["A001", "S001", "RM01", "CR01", "CP01", "CP02", "MK01", "MK02", "RS01", "RS02", "SQ01", "ADM01"]
    assert all(u["pw"].startswith("scrypt$") and u["pw_changed_at"] is None and u["logins"] == [] for u in saved)
    for d in demo:
        assert login(anon_client, d["email"], DEFAULT_PASSWORD).status_code == 200
