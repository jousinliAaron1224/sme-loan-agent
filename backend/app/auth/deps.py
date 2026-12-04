"""驗證依賴（鐵律 17：登入後才能用，權限在後端檢查）。

- `require_login`：掛在 `FastAPI(dependencies=[...])`，所有路由統一檢查一次。除了公開 API 白名單（`is_public`，
  鐵律 30／F-229），所有 `/api/*` 都要 `Authorization: Bearer <token>`；沒帶、竄改、過期、帳號不存在 → 401。
  通過後把使用者（dict，不含 pw、含 logins）放在 `request.state.user`（其他 router 讀這個，是約定）。
  例外：`GET /api/uploads/{file_id}` 另外接受 `?access_token=`（`<audio>` 不能帶標頭；計畫第 1 節）。
- `require_roles(*roles)`：角色限定的 API（覆核、審查部決定）。
- `require_admin`：`/api/admin/*`，只給 `perm == "admin"`。
- 錯誤格式：`HTTPException(status, detail={"detail": 中文訊息, "code": ..., "retry_after"?: 秒})`。
"""
from __future__ import annotations

from fastapi import HTTPException, Request

from . import store, tokens
from .roles import MODULE_WORKFLOW, ROLE_MODULES, role_name, workflows_for

PUBLIC_ROUTES = {("GET", "/api/health"), ("POST", "/api/auth/login")}
# 公開 API 白名單（鐵律 30、F-229）：結尾是 / 的是前綴（/api/partner/ 企業端、/api/public/ 個人端）；
# 沒有結尾 / 的只允許完全相同的路徑＋PUBLIC_ROUTES 裡的方法（擋掉 /api/healthX、GET /api/auth/login 這類）
PUBLIC_PREFIXES = ("/api/health", "/api/auth/login", "/api/partner/", "/api/public/")


def is_public(method: str, path: str) -> bool:
    """這個 (方法, 路由路徑) 不用行員登入？非 /api/* 一律不歸這裡管（回 False）。"""
    method = "GET" if method == "HEAD" else method
    for p in PUBLIC_PREFIXES:
        if p.endswith("/"):
            if path.startswith(p):
                return True
        elif path == p:
            return (method, path) in PUBLIC_ROUTES
    return False

QUERY_TOKEN_ROUTES = {("GET", "/api/uploads/{file_id}")}


def api_error(status: int, code: str, message: str, **extra) -> HTTPException:
    return HTTPException(status, detail={"detail": message, "code": code, **extra})


def unauthorized() -> HTTPException:
    return api_error(401, "unauthorized", "請重新登入。")


def forbidden_admin() -> HTTPException:
    return api_error(403, "forbidden", "這個操作需要「管理員」權限。")


def forbidden_roles(roles) -> HTTPException:
    """「這個功能需要「財管主管」角色。」；有多個非管理員角色時用「或」連起來。"""
    names = [role_name(r) for r in roles if r != "admin"] or [role_name(r) for r in roles]
    return api_error(403, "forbidden", f"這個功能需要{'或'.join(f'「{n}」' for n in names)}角色。")


def _route_key(request: Request) -> tuple[str, str]:
    route = request.scope.get("route")
    path = getattr(route, "path", None) or request.url.path
    method = "GET" if request.method == "HEAD" else request.method
    return method, path


def _token(request: Request, allow_query: bool) -> str:
    header = request.headers.get("authorization", "")
    if header.startswith("Bearer "):
        return header[len("Bearer "):].strip()
    if allow_query:
        return request.query_params.get("access_token", "")
    return ""


def user_from_token(token: str) -> dict | None:
    data = tokens.verify(token)
    u = store.get(data["u"]) if data else None
    return store.safe(u) if u else None


def require_login(request: Request) -> dict | None:
    key = _route_key(request)
    if not key[1].startswith("/api/") or is_public(*key):
        return None
    user = user_from_token(_token(request, key in QUERY_TOKEN_ROUTES))
    if user is None:
        raise unauthorized()
    request.state.user = user
    return user


def current_user(request: Request) -> dict:
    user = getattr(request.state, "user", None)
    if not user:
        raise unauthorized()
    return user


def require_roles(*roles: str):
    def dep(request: Request) -> dict:
        user = current_user(request)
        if user.get("role") not in roles:
            raise forbidden_roles(roles)
        return user
    return dep


def require_admin(request: Request) -> dict:
    user = current_user(request)
    if user.get("perm") != "admin":
        raise forbidden_admin()
    return user


def ensure_workflow(request: Request, workflow_id: str) -> None:
    """建 session 時：workflow_id 不在這個角色可用的流程 → 403（F-85）。"""
    user = current_user(request)
    if workflow_id in workflows_for(user.get("role", "")):
        return
    module = next((m for m, w in MODULE_WORKFLOW.items() if w == workflow_id), None)
    roles = [r for r, mods in ROLE_MODULES.items() if module in mods] or ["admin"]
    raise forbidden_roles(roles)


def actor_of(user: dict | None, fallback: str) -> tuple[str, str | None]:
    """F-94：稽核紀錄的操作者（姓名, user_id）；沒有登入資訊（例如測試直接呼叫工具）時用原本的固定姓名。"""
    if isinstance(user, dict) and user.get("user_id"):
        return user.get("name") or fallback, user["user_id"]
    return fallback, None


def request_actor(request, fallback: str) -> tuple[str, str | None]:
    return actor_of(getattr(request.state, "user", None), fallback)
