"""UI／UX 調整第三份（F-255～F-259、F-320，README 21.7～21.9）：T-HN-185～187、T-HN-188（前端部分）、T-HN-189、T-HN-202。
畫面行為由瀏覽器（Playwright／手動）驗收；這裡用原始碼做靜態檢查。T-HN-188 的後端部分在 test_auth_login.py，
T-HN-201 在 test_guide.py。"""
from __future__ import annotations

import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]


def _src(rel: str) -> str:
    return (REPO / rel).read_text(encoding="utf-8")


def test_T_HN_185_login_has_no_motto():
    page = _src("frontend/src/auth/LoginPage.tsx")
    assert "數字由程式算" not in page and "決定由人做" not in page
    assert "華南銀行 行員專用" in page and "金融 AI 工作台" in page


def test_T_HN_186_home_has_no_greeting():
    home = _src("frontend/src/shell/HomePage.tsx")
    for word in ("早安", "午安", "晚安", "home-hello"):
        assert word not in home, word


def test_T_HN_187_nav_height_72():
    # 後台導覽列在 UIUX 第四份 F-321 改成 80px（T-HN-203）；官網維持 72px
    shell = _src("frontend/src/shell/shell.css")
    m = re.search(r"\.shell-nav \{[^}]*height: (\d+)px", shell)
    assert m and int(m.group(1)) == 80
    brand = _src("web/src/brand/brand.css")
    assert re.search(r"--site-nav-h: 72px", brand)
    # 官網小幫手頁高度跟著導覽列變數走（輸入框不被擠出畫面）
    assert "calc(100dvh - var(--site-nav-h))" in _src("web/src/other/other.css")


def test_T_HN_188_frontend_only_401_clears_token():
    api = _src("frontend/src/api.ts")
    body = api.split("export async function authFetch", 1)[1].split("\n}\n", 1)[0]
    assert body.count('setToken("")') == 1
    assert re.search(r'if \(res\.status === 401[^{]*\{\s*setToken\(""\)', body)


def test_T_HN_189_user_menu():
    menu = _src("frontend/src/auth/UserMenu.tsx")
    code = "\n".join(line for line in menu.splitlines() if not line.lstrip().startswith("//"))
    assert "其他示範" not in code and "流程 R" not in code and 'href("retail")' not in code
    # 「帳號管理」（只有管理員）與「前往官方網站」同一組
    group = re.search(r'<div className="um-menu">\s*\{isAdmin && \(\s*<a role="menuitem" href=\{href\("admin_users"\)\}.*?</div>',
                      code, re.S)
    assert group and "前往官方網站" in group.group(0)
    # #/retail 路由保留
    assert 'retail: { path: "/retail"' in _src("frontend/src/router.ts")


def test_T_HN_202_business_has_no_demo_tag():
    customer = _src("web/src/business/pages/Customer.tsx")
    assert '<span className="tag">示範資料</span>' not in customer
    assert "開啟新對話" in customer or "開啟新對話" in _src("web/src/business/CustomerApp.tsx")
