"""UI／UX 調整第四份（F-321～F-324，README 21.10～21.12）：T-HN-203～207。
畫面行為（尺寸、對齊、切換角色）由瀏覽器（Playwright／手動）驗收；這裡用原始碼做靜態檢查，防止改回去。"""
from __future__ import annotations

import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]


def _src(rel: str) -> str:
    return (REPO / rel).read_text(encoding="utf-8")


def test_T_HN_203_nav_size():
    css = _src("frontend/src/shell/shell.css")
    m = re.search(r"\.shell-nav \{[^}]*height: (\d+)px", css)
    assert m and int(m.group(1)) == 80
    # 中英文之間 4px、中文 22px；導覽項目間距 40px（12/4 Brian 改，原 28px）、17px、不換行
    assert ".shell-brand .auth-lockup-text { gap: 4px;" in css
    assert ".shell-brand .auth-lockup-text b { font-size: 22px; }" in css
    links = re.search(r"\.shell-links \{[^}]*\}", css).group(0)
    assert "gap: 40px" in links
    a = re.search(r"\.shell-links a \{[^}]*\}", css).group(0)
    assert "font-size: 17px" in a and "white-space: nowrap" in a
    # logo 最左、使用者按鈕最右（絕對定位，不會被導覽項目擠到）
    assert re.search(r"\.shell-brand \{[^}]*position: absolute; left: 24px", css)
    assert re.search(r"\.shell-user \{[^}]*position: absolute; right: 24px", css)


def test_T_HN_204_nav_aligns_with_content():
    css = _src("frontend/src/shell/shell.css")
    # 12/4 Brian 改：導覽項目整組在整條橫欄置中（取代「左緣對齊內容區」），不壓到 logo 與使用者按鈕
    links = re.search(r"\.shell-links \{[^}]*\}", css).group(0)
    assert "left: 50%" in links and "translateX(-50%)" in links
    assert "max-width: calc(100% - 2 * var(--shell-brand-end))" in links
    assert "max-width: var(--content-max)" in re.search(r"\.home-wrap \{[^}]*\}", css).group(0)


def test_T_HN_205_list_groups_collapsed_by_default():
    page = _src("frontend/src/guided/GuidedPage.tsx")
    assert "setClosed" not in page  # 舊的「預設展開」寫法
    assert "{open[g.label] &&" in page
    assert "g-list-open:${module}:${me?.user_id" in page  # sessionStorage key 帶模組與 user_id
    assert "sessionStorage.setItem(openKey" in page
    assert "x.items.some((it) => it.id === subjectId)" in page  # 網址帶的選取自動展開
    auth = _src("frontend/src/auth/AuthContext.tsx")
    assert 'startsWith("g-list-open:")' in auth  # 登出清掉
    assert "min-height: 44px" in _src("frontend/src/guided/guided.css")


def test_T_HN_206_no_effect_returns_value():
    # 白畫面原因：useEffect 的箭頭函式直接回傳 scrollIntoView()（新版 Chrome 回傳 Promise），React 卸載時把它當清除函式呼叫而丟錯。
    # 後台所有 useEffect／useLayoutEffect 的箭頭函式一律用大括號。
    bad = []
    for f in (REPO / "frontend/src").rglob("*.tsx"):
        for i, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
            if re.search(r"use(Layout)?Effect\(\(\) => (?!\{)", line):
                bad.append(f"{f.relative_to(REPO)}:{i}")
    assert not bad, bad
    app = _src("frontend/src/App.tsx")
    assert "key={me.user_id}" in app  # 換人登入整個工作區重建
    assert "key={`${w.route}-${viewFor(w.route)}`}" in app  # 換檢視身分重建工作台


def test_T_HN_207_error_boundary():
    eb = _src("frontend/src/shell/ErrorBoundary.tsx")
    assert "getDerivedStateFromError" in eb
    assert "這個頁面暫時無法顯示" in eb and "回首頁" in eb and "重新載入" in eb
    assert "error.message" not in eb  # 技術訊息不上畫面（鐵律 34）
    app = _src("frontend/src/App.tsx")
    assert "<ErrorBoundary resetKey=" in app and "<CrashTest />" in app
    assert "<ErrorBoundary>" in _src("frontend/src/main.tsx")
