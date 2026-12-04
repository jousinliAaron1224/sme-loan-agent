"""帳號 API（F-82～F-88，README 14.3.5）。main.py 用 include_router 掛上來；規則逐行對照法巴版 api/acct.js。

| 方法 | 路徑 | 用途 | 權限 |
|---|---|---|---|
| POST | /api/auth/login | {email, password, remember, device} → {token, expires_at, user} | 不用登入 |
| GET | /api/me | 自己的資料（不含 pw）＋logins＋modules＋role_name、dept、view | 登入 |
| PATCH | /api/me | 只接受 name、contact_email、ext、title、avatar_color；帶 role／perm → 403 | 登入 |
| POST | /api/me/password | {current_password, new_password} | 登入 |
| GET | /api/me/logins | 最近 10 筆登入紀錄 | 登入 |
| GET | /api/users | 名冊：user_id、name、role、avatar_color（不含 Email） | 登入 |
| GET | /api/admin/users | 全部帳號＋last_login＋default_password | 管理員 |
| PATCH | /api/admin/users/{user_id} | 改 name、role、perm（至少保留一位管理員） | 管理員 |
| POST | /api/admin/users/{user_id}/reset-password | 密碼重設為預設 | 管理員 |
| GET | /api/admin/audit | 帳號稽核紀錄（新的在前） | 管理員 |

登出：前端丟掉 token 就好（token 無狀態）。錯誤一律 `{"detail": {"detail": 中文訊息, "code": ...}}`。
"""
from __future__ import annotations

import datetime as dt
import re

from fastapi import APIRouter, Depends, Request

from .auth import audit, lockout, store, tokens
from .auth.deps import api_error, current_user, forbidden_admin, require_admin
from .auth.passwords import DEFAULT_PASSWORD, check_pw, hash_pw, pw_problem
from .auth.roles import PERMS, ROLES, ROLE_VIEW, modules_for
from .auth.clock import now_iso

router = APIRouter(prefix="/api")

SELF_FIELDS = ("name", "contact_email", "ext", "title", "avatar_color")
ADMIN_FIELDS = ("name", "role", "perm")
EMAIL_RE = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
EXT_RE = re.compile(r"^[0-9]{1,6}$")


# ---------- 對外的形狀（frontend/src/auth/types.ts） ----------

def me_view(u: dict) -> dict:
    """Me：帳號欄位（不含 pw）＋role_name、dept、modules、view、logins。"""
    role = u.get("role", "")
    info = ROLES.get(role, {})
    return {**store.pub(u), "role_name": info.get("name", role), "dept": info.get("dept", ""),
            "modules": modules_for(role), "view": ROLE_VIEW.get(role, "advisor"),
            "logins": list(u.get("logins") or [])}


def admin_row(u: dict) -> dict:
    """AdminUserRow：帳號欄位（不含 pw）＋last_login＋default_password。"""
    logins = u.get("logins") or []
    return {**store.pub(u), "last_login": (logins[0] or {}).get("ts") if logins else None,
            "default_password": u.get("pw_changed_at") is None}


async def json_body(request: Request) -> dict:
    """同法巴版 body()：讀不到或不是物件就當空物件。不用 pydantic 的 body 驗證，
    因為 422 會把請求內容（可能含密碼）原樣回在錯誤裡（鐵律 18）。"""
    try:
        b = await request.json()
    except Exception:  # noqa: BLE001 — 空 body、不是 JSON 都當 {}
        return {}
    return b if isinstance(b, dict) else {}


def _check_fields(b: dict, allowed: tuple[str, ...]) -> dict:
    out: dict[str, str] = {}
    for k, v in b.items():
        if k not in allowed:
            raise api_error(400, "bad_request", f"不能修改「{k}」。")
        out[k] = "" if v is None else str(v).strip()
    if "name" in out and (not out["name"] or len(out["name"]) > 20):
        raise api_error(400, "bad_request", "姓名最多 20 個字。" if out["name"] else "請輸入姓名。")
    if out.get("contact_email") and not EMAIL_RE.match(out["contact_email"]):
        raise api_error(400, "bad_request", "Email 格式不正確。")
    if out.get("ext") and not EXT_RE.match(out["ext"]):
        raise api_error(400, "bad_request", "分機只能是 1–6 位數字。")
    if out.get("title") and len(out["title"]) > 30:
        raise api_error(400, "bad_request", "職稱最多 30 個字。")
    if "avatar_color" in out and out["avatar_color"] not in store.COLORS:
        raise api_error(400, "bad_request", "頭像顏色不在可選的清單內。")
    if "role" in out and out["role"] not in ROLES:
        raise api_error(400, "bad_request", "角色不正確。")
    if "perm" in out and out["perm"] not in PERMS:
        raise api_error(400, "bad_request", "權限不正確。")
    return out


def _me_record(request: Request) -> dict:
    """目前登入者的完整帳號（含 pw，只在這個模組內部用）。"""
    u = store.get(current_user(request)["user_id"])
    if u is None:
        raise api_error(401, "unauthorized", "請重新登入。")
    return u


# ---------- 登入 ----------

@router.post("/auth/login")
def login(b: dict = Depends(json_body)) -> dict:
    email, pw = str(b.get("email") or "").strip().lower(), str(b.get("password") or "")
    if not email or not pw:
        raise api_error(400, "bad_request", "請輸入 Email 和密碼。")
    left = lockout.seconds_left(email)
    if left > 0:
        raise api_error(429, "locked", f"密碼錯誤次數過多，請 {left} 秒後再試。", retry_after=left)
    u = store.by_email(email)
    if not u or not check_pw(pw, u.get("pw")):
        locked, remaining = lockout.record_failure(email)
        if locked:
            raise api_error(429, "locked", f"密碼錯誤次數過多，請 {lockout.LOCK_SEC} 秒後再試。",
                            retry_after=lockout.LOCK_SEC)
        raise api_error(401, "invalid_login", f"Email 或密碼不正確，還可以再試 {remaining} 次。")
    lockout.record_success(email)
    u = store.add_login(u, str(b.get("device") or "")[:60] or "未知裝置")
    token, exp = tokens.issue(u["user_id"], bool(b.get("remember")))
    expires_at = dt.datetime.fromtimestamp(exp / 1000, dt.timezone.utc).isoformat(timespec="milliseconds")
    return {"token": token, "expires_at": expires_at.replace("+00:00", "Z"), "user": me_view(u)}


# ---------- 自己的帳號 ----------

@router.get("/me")
def get_me(request: Request) -> dict:
    return me_view(_me_record(request))


@router.patch("/me")
def patch_me(request: Request, b: dict = Depends(json_body)) -> dict:
    if "role" in b or "perm" in b:
        raise forbidden_admin()
    patch = _check_fields(b, SELF_FIELDS)
    u = _me_record(request)
    u.update(patch, updated_at=now_iso())
    store.put(u)
    return me_view(u)


@router.post("/me/password")
def change_password(request: Request, b: dict = Depends(json_body)) -> dict:
    cur, new = str(b.get("current_password") or ""), b.get("new_password")
    u = _me_record(request)
    if not check_pw(cur, u.get("pw")):
        raise api_error(400, "wrong_password", "目前密碼不正確。")
    bad = pw_problem(new)
    if bad:
        raise api_error(400, "weak_password", bad)
    if new == cur:
        raise api_error(400, "same_password", "新密碼不能和目前密碼相同。")
    u["pw"] = hash_pw(new)
    u["pw_changed_at"] = u["updated_at"] = now_iso()
    store.put(u)
    return {"ok": True, "pw_changed_at": u["pw_changed_at"]}


@router.get("/me/logins")
def my_logins(request: Request) -> list[dict]:
    return list(_me_record(request).get("logins") or [])


@router.get("/users")
def users() -> list[dict]:
    """名冊（頭像與「操作者」顯示用）：不含 Email。"""
    return [{k: u.get(k) for k in ("user_id", "name", "role", "avatar_color")} for u in store.all_users()]


# ---------- 帳號管理（管理員） ----------

@router.get("/admin/users", dependencies=[Depends(require_admin)])
def admin_users() -> list[dict]:
    return [admin_row(u) for u in store.all_users()]


def _target(user_id: str) -> dict:
    t = store.get(user_id)
    if t is None:
        raise api_error(404, "not_found", "找不到這個使用者。")
    return t


@router.patch("/admin/users/{user_id}")
def admin_patch_user(user_id: str, admin: dict = Depends(require_admin), b: dict = Depends(json_body)) -> dict:
    t = _target(user_id)
    patch = _check_fields(b, ADMIN_FIELDS)
    if (patch.get("perm") and patch["perm"] != "admin" and t.get("perm") == "admin"
            and sum(1 for x in store.all_users() if x.get("perm") == "admin") <= 1):
        raise api_error(409, "last_admin", "至少要保留一位管理員。")
    before = {k: t.get(k) for k in ADMIN_FIELDS}
    t.update(patch, updated_at=now_iso())
    store.put(t)
    for k, v in patch.items():
        if v != before[k]:
            action = {"perm": "change_perm", "role": "change_role"}.get(k, "change_name")
            audit.append(admin["user_id"], action, user_id, before[k], v, actor_name=admin.get("name", ""))
    return admin_row(t)


@router.post("/admin/users/{user_id}/reset-password")
def admin_reset_password(user_id: str, admin: dict = Depends(require_admin)) -> dict:
    t = _target(user_id)
    before = t.get("pw_changed_at")
    t["pw"] = hash_pw(DEFAULT_PASSWORD)
    t["pw_changed_at"] = None
    t["updated_at"] = now_iso()
    store.put(t)
    audit.append(admin["user_id"], "reset_password", user_id, before, None, actor_name=admin.get("name", ""))
    return admin_row(t)


@router.get("/admin/audit", dependencies=[Depends(require_admin)])
def admin_audit() -> list[dict]:
    """帳號稽核紀錄（P1，F-95）：新的在前。"""
    return audit.entries()
