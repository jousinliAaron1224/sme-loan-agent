"""官網與後台分站（F-226、F-229、鐵律 30～31）：T-HN-133 兩個網站都在、T-HN-134 掛載順序、T-HN-135 一邊沒 build、
T-HN-136 公開 API 界線、T-HN-137 兩邊不互相 import。T-HN-139（舊網址轉址）是前端行為，由瀏覽器驗收。"""
from __future__ import annotations

import re
from pathlib import Path

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from app.auth.deps import PUBLIC_PREFIXES, is_public, require_login
from app.main import SITE_ROUTE_NAMES, app, mount_sites

REPO = Path(__file__).resolve().parents[2]
WEB_TITLE, STAFF_TITLE = "AI 金融夥伴", "金融 AI 工作台"


def _dist(root: Path, title: str) -> Path:
    root.mkdir(parents=True)
    (root / "index.html").write_text(f"<!doctype html><title>{title}</title><div id=root></div>", encoding="utf-8")
    (root / "assets").mkdir()
    (root / "assets" / "app.js").write_text(f"/* {title} */", encoding="utf-8")
    return root


def _site_app(staff_dir: Path, web_dir: Path) -> FastAPI:
    """跟正式 app 同一份 /api 路由與登入檢查，只換掉兩個網站的位置。"""
    test_app = FastAPI(dependencies=[Depends(require_login)])
    test_app.router.routes.extend(r for r in app.router.routes if getattr(r, "name", None) not in SITE_ROUTE_NAMES)
    mount_sites(test_app, staff_dir, web_dir)
    return test_app


@pytest.fixture()
def sites(tmp_path, fresh_accounts):
    staff, web = _dist(tmp_path / "staff", STAFF_TITLE), _dist(tmp_path / "web", WEB_TITLE)

    def make(staff_ok: bool = True, web_ok: bool = True) -> TestClient:
        return TestClient(_site_app(staff if staff_ok else tmp_path / "nope1", web if web_ok else tmp_path / "nope2"))
    return make


def _is_json(r) -> bool:
    return r.headers.get("content-type", "").startswith("application/json")


# ---------------------------------------------------------------- T-HN-133
def test_T_HN_133_both_sites_and_api(sites):
    c = sites()
    r = c.get("/")
    assert r.status_code == 200 and WEB_TITLE in r.text
    r = c.get("/staff/")
    assert r.status_code == 200 and STAFF_TITLE in r.text
    r = c.get("/api/health")
    assert r.status_code == 200 and _is_json(r) and r.json().get("status")
    assert WEB_TITLE in c.get("/assets/app.js").text
    assert STAFF_TITLE in c.get("/staff/assets/app.js").text


def test_T_HN_133_staff_without_slash_redirects(sites):
    r = sites().get("/staff", follow_redirects=False)
    assert r.status_code in (301, 302, 307, 308) and r.headers["location"] == "/staff/"
    assert STAFF_TITLE in sites().get("/staff").text


def test_T_HN_133_real_app_uses_settings():
    from app.main import settings
    names = {getattr(r, "name", None) for r in app.router.routes}
    assert set(SITE_ROUTE_NAMES) <= names
    assert settings.staff_static_dir.name == "dist" and settings.web_static_dir.name == "dist"


# ---------------------------------------------------------------- T-HN-134
def test_T_HN_134_mount_order(sites):
    c = sites()
    # /staff/任意路徑 不會被官網接走（官網沒有這個檔也不會回官網 index）
    r = c.get("/staff/assets/app.js")
    assert STAFF_TITLE in r.text and WEB_TITLE not in r.text
    r = c.get("/staff/no-such-file.js")
    assert r.status_code == 404 and WEB_TITLE not in r.text
    # /api/不存在 → 404 JSON，不是 index.html
    for path in ("/api/不存在", "/api/nope/deeper", "/api/partner-x"):
        r = c.get(path)
        assert r.status_code == 404 and _is_json(r), (path, r.status_code, r.text[:80])
        assert "<html" not in r.text.lower() and WEB_TITLE not in r.text
    # 路由在靜態檔之前：真的 API 照常
    assert c.get("/api/me").status_code == 401


def test_T_HN_134_order_in_route_table():
    names = [getattr(r, "name", None) for r in app.router.routes]
    i_health = next(i for i, r in enumerate(app.router.routes) if getattr(r, "path", "") == "/api/health")
    assert i_health < names.index("api_not_found") < names.index("staff") < names.index("web")


# ---------------------------------------------------------------- T-HN-135
def test_T_HN_135_web_missing(sites):
    c = sites(web_ok=False)
    r = c.get("/")
    assert r.status_code == 200 and "官網尚未 build" in r.text
    assert STAFF_TITLE in c.get("/staff/").text
    assert c.get("/api/health").status_code == 200
    assert c.get("/api/不存在").status_code == 404


def test_T_HN_135_staff_missing(sites):
    c = sites(staff_ok=False)
    r = c.get("/staff/")
    assert r.status_code == 200 and "後台尚未 build" in r.text and WEB_TITLE not in r.text
    assert WEB_TITLE in c.get("/").text
    assert c.get("/api/health").status_code == 200


def test_T_HN_135_both_missing(sites):
    c = sites(staff_ok=False, web_ok=False)
    assert "官網尚未 build" in c.get("/").text
    assert "後台尚未 build" in c.get("/staff/").text
    assert c.get("/api/health").status_code == 200


# ---------------------------------------------------------------- T-HN-136
def _walk(routes):
    for r in routes:
        if hasattr(r, "effective_route_contexts"):
            yield from r.effective_route_contexts()
        else:
            yield r


def _api_routes() -> list[tuple[str, str]]:
    out = set()
    for r in _walk(app.routes):
        path, methods = getattr(r, "path", ""), getattr(r, "methods", None) or set()
        if path.startswith("/api/"):
            out |= {(m, path) for m in methods if m != "HEAD"}
    return sorted(out)


# 行員端資料的特徵：帳號 email、完整假身分證號、稽核紀錄
STAFF_LEAKS = (re.compile(r"@workbench\.demo"), re.compile(r"FAKE-ID-[A-Z]\d{6,}"), re.compile(r"\baudit", re.I))


def test_T_HN_136_whitelist_shape():
    assert PUBLIC_PREFIXES == ("/api/health", "/api/auth/login", "/api/partner/", "/api/public/")
    assert is_public("GET", "/api/health") and is_public("HEAD", "/api/health")
    assert is_public("POST", "/api/auth/login")
    assert is_public("GET", "/api/partner/customer") and is_public("GET", "/api/public/anything")
    for method, path in [("GET", "/api/healthX"), ("GET", "/api/health/x"), ("POST", "/api/health"),
                         ("GET", "/api/auth/login"), ("POST", "/api/auth/loginX"), ("POST", "/api/auth/logout"),
                         ("GET", "/api/partner"), ("GET", "/api/partnerX/a"), ("GET", "/api/publicX"),
                         ("GET", "/api/me"), ("GET", "/staff/"), ("GET", "/")]:
        assert not is_public(method, path), (method, path)


def test_T_HN_136_non_public_requires_login(anon_client):
    bad = []
    for method, path in _api_routes():
        if is_public(method, path):
            continue
        r = anon_client.request(method, re.sub(r"\{[^}]+\}", "x", path))
        if r.status_code != 401:
            bad.append(f"{method} {path} → {r.status_code}")
    assert not bad, f"不在白名單卻不用登入：{bad}"


def test_T_HN_136_public_get_has_no_staff_data(anon_client, no_network):
    public_gets = [p for m, p in _api_routes() if m == "GET" and is_public(m, p)]
    assert "/api/health" in public_gets and any(p.startswith("/api/partner/") for p in public_gets)
    leaks = []
    for path in public_gets:
        r = anon_client.get(re.sub(r"\{[^}]+\}", "x", path))   # 需要參數的用假參數，回 4xx 也可以
        assert r.status_code < 500, (path, r.status_code)
        if not (_is_json(r) or r.headers.get("content-type", "").startswith("text/")):
            continue
        for pat in STAFF_LEAKS:
            if m := pat.search(r.text):
                leaks.append(f"{path}：{m.group(0)}")
    assert not leaks, f"公開 API 回了行員端資料：{leaks}"


# ---------------------------------------------------------------- T-HN-137
IMPORT_RE = re.compile(r"""(?:import|from)\s*(?:[^'"]*?\sfrom\s*)?['"]([^'"]+)['"]|import\(\s*['"]([^'"]+)['"]\s*\)""")


def _imports(src: Path):
    for f in src.rglob("*"):
        if f.suffix in (".ts", ".tsx", ".js", ".jsx", ".css") and "node_modules" not in f.parts:
            text = f.read_text(encoding="utf-8", errors="ignore")
            for m in IMPORT_RE.finditer(text):
                spec = m.group(1) or m.group(2)
                target = (f.parent / spec).resolve() if spec.startswith(".") else None
                yield f, spec, target


def _check_no_cross(src_dir: str, other_dir: str):
    src = REPO / src_dir
    if not src.is_dir():
        pytest.skip(f"{src_dir} 還不存在")
    other = (REPO / other_dir).resolve()
    bad = []
    for f, spec, target in _imports(src):
        if (target and (target == other or other in target.parents)) or re.search(rf"(^|/){other_dir.split('/')[0]}/", spec):
            bad.append(f"{f.relative_to(REPO)} → {spec}")
    assert not bad, f"{src_dir} import 了 {other_dir}：{bad}"


def test_T_HN_137_web_does_not_import_frontend():
    _check_no_cross("web/src", "frontend")


def test_T_HN_137_frontend_does_not_import_web():
    _check_no_cross("frontend/src", "web")


def test_T_HN_135_notice_only_on_home(sites):
    c = sites(staff_ok=False, web_ok=False)
    assert c.get("/etc/passwd").status_code == 404
    assert c.get("/staff/assets/x.js").status_code == 404
