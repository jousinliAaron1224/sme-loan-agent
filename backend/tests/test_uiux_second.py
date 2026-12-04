"""UI／UX 調整第二份（F-250～F-254，README 21.5／21.6）：T-HN-180～184。
T-HN-180～183 的畫面行為由瀏覽器（Playwright／手動）驗收；這裡用原始碼做靜態檢查，T-HN-184 測帳號檔一次性轉換。"""
from __future__ import annotations

import json
import re
from pathlib import Path

from app.auth import store as auth_store

REPO = Path(__file__).resolve().parents[2]


def _src(rel: str) -> str:
    return (REPO / rel).read_text(encoding="utf-8")


def test_T_HN_180_home_nav_has_no_tabs():
    shell = _src("web/src/site/SiteShell.tsx")
    assert 'const isHome = current === "home"' in shell
    # 分頁、回首頁、漢堡選單都包在 !isHome 裡；logo 每一頁都連回 #/
    assert shell.count("{!isHome && (") == 2
    assert 'className="site-home-link" href="#/"' in shell


def test_T_HN_181_home_simplified():
    home = _src("web/src/pages/HomePage.tsx")
    for gone in ("從理財規劃到企業融資", "每個數字都有出處", "不用登入就能體驗", "site-features"):
        assert gone not in home, gone
    for cta in ("我是個人客戶", "我是企業客戶", "問問 AI 小幫手"):
        assert cta in home
    css = _src("web/src/site/site.css")
    m = re.search(r"\.site-page\.site-hero h1 \{[^}]*font-size: (\d+)px", css)
    assert m and int(m.group(1)) >= 60


def test_T_HN_182_footer_only_staff_link():
    shell = _src("web/src/site/SiteShell.tsx")
    assert "所有客戶與資料皆為虛構" not in shell
    assert '<a href="/staff/">行員後台 →</a>' in shell


def test_T_HN_183_admin_users_simplified():
    page = _src("frontend/src/auth/AdminUsersPage.tsx")
    for gone in ("<th>上次登入</th>", "預設密碼\" : \"已自訂", "管理行員帳號的角色", "角色決定登入後能用哪些模組",
                 "{ROLES[k].name}（{ROLES[k].dept}）"):
        assert gone not in page, gone
    assert "重設密碼\n" in page
    assert "（你）" in page


def test_T_HN_184_staff_names_without_fictional_suffix(tmp_path, monkeypatch):
    for rel in ("data/auth/demo_accounts.json", "data/wealth/advisors.json", "data/marketing/advisors.json"):
        for it in json.loads(_src(rel))["items"]:
            assert "虛構" not in it["name"], (rel, it["name"])
    for rel in ("data/credit/cases.json", "data/partner/credit/cases.json"):
        for c in json.loads(_src(rel))["items"]:
            assert "虛構" not in c["rm_name"], rel

    # 用含「周理專（虛構）」的舊 accounts.json 啟動 → 姓名轉換、其他欄位不變、寫回檔案
    old = {"items": [
        {"user_id": "A001", "name": "周理專（虛構）", "email": "advisor@workbench.demo", "role": "advisor",
         "perm": "member", "pw": "scrypt$fake$hash", "pw_changed_at": None, "logins": []},
        {"user_id": "ADM01", "name": "系統管理員(虛構)", "email": "admin@workbench.demo", "role": "admin",
         "perm": "admin", "pw": "scrypt$fake$hash2", "pw_changed_at": None, "logins": []},
        {"user_id": "X01", "name": "王小明", "email": "x@workbench.demo", "role": "advisor",
         "perm": "member", "pw": "h3", "pw_changed_at": None, "logins": []},
    ]}
    path = tmp_path / "accounts.json"
    path.write_text(json.dumps(old, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setenv("ACCOUNTS_FILE", str(path))
    auth_store.reload()
    try:
        a, adm, x = auth_store.get("A001"), auth_store.get("ADM01"), auth_store.get("X01")
        assert (a["name"], a["email"], a["pw"], a["role"]) == ("周理專", "advisor@workbench.demo", "scrypt$fake$hash", "advisor")
        assert (adm["name"], adm["pw"]) == ("系統管理員", "scrypt$fake$hash2")
        assert x["name"] == "王小明"
        saved = {u["user_id"]: u for u in json.loads(path.read_text(encoding="utf-8"))["items"]}
        assert saved["A001"]["name"] == "周理專" and saved["A001"]["pw"] == "scrypt$fake$hash"
    finally:
        monkeypatch.undo()
        auth_store.reload()
