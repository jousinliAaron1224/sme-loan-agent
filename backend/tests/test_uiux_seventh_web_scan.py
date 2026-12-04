"""UI／UX 第七份 F-364：官網全頁掃描（T-HN-262；文件原編號 T-HN-249，依主代理更正 247→260…250→263）。一律離線（mock）。

照第五份 test_uiux_fifth_scan.py（T-HN-242）的做法，範圍換成官網：
  (a) 官網原始碼：web/src 底下 .tsx／.ts 含中文的字串不含禁用字（程式註解、不含中文的程式用字串不算）。
  (b) data/public/**：會送到畫面的欄位經過顯示過濾後不含禁用字（「_」開頭的內部說明欄位、id／patterns 等不算）。
  (c) 小幫手 mock 劇本送到畫面的文字：六個劇本走一遍，所有事件（文字、選項、推薦卡、緊急卡、留言摘要）經過顯示過濾後不含禁用字。
  (d) 官網的 web/src/lib/displayText.ts 跟後台 frontend/src/lib/displayText.ts 規則一字不差（鐵律 31：複製、不 import）。
官網企業端 web/src/business/** 由另一個代理同時在改：先列在 PENDING_DIRS（允許清單），改完把它從清單拿掉即可納入掃描。
FAKE- 開頭的遮罩證號例外。
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from app.display_text import display_text
from test_guide import chat, guide  # noqa: F401  （guide 是 fixture：測試用 app＋小幫手路由）

ROOT = Path(__file__).resolve().parents[2]
WEB = ROOT / "web" / "src"
PUBLIC = ROOT / "data" / "public"

BANNED = ["示範", "模擬", "虛構", "黑客松", "mock", "AI 做了什麼", "不能往下", "綠燈", "黃燈", "紅燈"]
# 待補：另一個代理正在改的資料夾（改完拿掉，就會納入 (a) 的掃描）
PENDING_DIRS: list[str] = []
# 規則表本身（裡面就是要過濾的字）
SKIP_FILES = {"lib/displayText.ts"}
# 小幫手前端 mock（只在網址加 ?demo=1 時用）的觸發關鍵字不是畫面文字；目前沒有例外
ALLOW: list[str] = []

_STR = re.compile(r'"((?:[^"\\\n]|\\.)*)"|\'((?:[^\'\\\n]|\\.)*)\'|`((?:[^`\\]|\\.)*)`|>([^<>{}\n]+)<')


def banned_in(text: str) -> list[str]:
    t = text
    for a in ALLOW:
        t = t.replace(a, "")
    t = re.sub(r"FAKE-[A-Za-z0-9_*\-]+", "", t)
    return [w for w in BANNED if w in t]


def _strip_comments(src: str) -> str:
    src = re.sub(r"/\*.*?\*/", "", src, flags=re.S)
    src = re.sub(r"\{/\*.*?\*/\}", "", src, flags=re.S)
    return "\n".join(re.sub(r"(^|\s)//.*$", "", line) for line in src.splitlines())


def _ui_strings(path: Path) -> list[str]:
    src = _strip_comments(path.read_text(encoding="utf-8"))
    out = []
    for m in _STR.finditer(src):
        s = next(g for g in m.groups() if g is not None)
        if s.strip() and re.search(r"[一-鿿]", s):  # 只看含中文的字串（className、mode === "mock" 這類不算）
            out.append(s)
    return out


# ── (a) 官網原始碼 ──
def test_T_HN_262_web_source_has_no_banned_words():
    hits = []
    for p in sorted(WEB.rglob("*.ts*")):
        rel = p.relative_to(WEB).as_posix()
        if rel in SKIP_FILES or rel.split("/")[0] in PENDING_DIRS:
            continue
        for s in _ui_strings(p):
            bad = banned_in(s)
            if bad:
                hits.append(f"{rel}: {s[:60]} → {bad}")
    assert not hits, "\n".join(hits)


def test_T_HN_262_scan_covers_web_pages():
    """掃描範圍有涵蓋官網的首頁、個人、小幫手、外框（避免資料夾改名後默默沒掃到）。"""
    scanned = {p.relative_to(WEB).as_posix() for p in WEB.rglob("*.ts*")}
    for f in ("pages/HomePage.tsx", "pages/PersonalPage.tsx", "other/GuideChat.tsx", "other/HandoffForm.tsx",
              "personal/AccountsPage.tsx", "personal/CheckupPage.tsx", "site/SiteShell.tsx"):
        assert f in scanned, f


# ── (b) data/public ──
_NOT_SHOWN = {"id", "rule_id", "patterns", "keywords", "route", "status", "segment", "as_of", "text"}


def _shown(obj) -> list[str]:
    if isinstance(obj, str):
        return [obj]
    if isinstance(obj, list):
        return [t for x in obj for t in _shown(x)]
    if isinstance(obj, dict):
        return [t for k, v in obj.items() if not k.startswith("_") and k not in _NOT_SHOWN for t in _shown(v)]
    return []


@pytest.mark.parametrize("path", sorted(PUBLIC.glob("*.json")), ids=lambda p: p.name)
def test_T_HN_262_public_data_screen_text(path):
    texts = [display_text(t) for t in _shown(json.loads(path.read_text(encoding="utf-8")))]
    hits = [(t[:60], banned_in(t)) for t in texts if banned_in(t)]
    assert not hits, hits
    # 過濾後不能留下「（：」「（）」這種殘骸（例如原文「（示範：每日 10 萬元）」）
    assert not [t for t in texts if re.search(r"[（(]\s*[：:)）]", t)]


# ── (c) 小幫手 mock 劇本 ──
SCRIPTS = {
    "1 小吃店換設備": ["我開一間小吃店，想換冰箱跟爐具，可是現金不太夠", "50～300 萬"],
    "2 存錢理財": ["我想開始存錢或理財", "5 千～2 萬"],
    "3 進度": ["上禮拜送的貸款申請到哪了？"],
    "4 ATM 詐騙": ["剛剛有人打電話說我的分期設定錯了，叫我去 ATM 操作"],
    "5 股票": ["你推薦我買哪支股票？"],
    "6 開戶＋身分證": ["開戶要帶什麼？", "我身分證是 A123456789"],
    "開場選項": ["個人", "我想看帳戶與支出", "我的卡片遺失或可能被詐騙", "我也不確定", "我想找真人"],
}


def _event_texts(e: dict) -> list[str]:
    t = e["type"]
    if t == "text_delta":
        return [e["text"]]
    if t == "choices":
        return [e.get("question") or "", *e["options"]]
    if t == "feature_cards":
        return [e.get("summary") or ""] + [x for c in e["cards"] for x in (c.get("name", ""), c.get("reason", ""), c.get("summary", ""))]
    if t == "emergency_card":
        return [e.get("title") or ""] + [x for s in e["sections"] for x in [s.get("title") or "", *s["lines"]]]
    if t == "handoff_form":
        return [e.get("summary") or ""]
    if t == "error":
        return [e["message"]]
    return []


@pytest.mark.parametrize("name", list(SCRIPTS))
def test_T_HN_262_guide_mock_screen_text(guide, no_network, name):  # noqa: F811
    hits = []
    for i, msg in enumerate(SCRIPTS[name]):
        events = chat(guide, f"scan{abs(hash(name)) % 10**6}", msg)
        assert events and events[-1].get("status") == "completed", events[-1:]
        screen = display_text("\n".join(x for e in events for x in _event_texts(e)))
        if banned_in(screen):
            hits.append((i, msg, banned_in(screen)))
    assert not hits, hits


# ── (d) 官網與後台的顯示過濾規則一致 ──
def _code(path: Path) -> str:
    return "\n".join(l for l in path.read_text(encoding="utf-8").splitlines() if not l.startswith("//"))


def test_T_HN_262_web_display_text_same_rules_as_staff():
    web = WEB / "lib" / "displayText.ts"
    staff = ROOT / "frontend" / "src" / "lib" / "displayText.ts"
    assert web.exists(), "官網缺 web/src/lib/displayText.ts"
    assert _code(web) == _code(staff), "官網與後台的 displayText 規則不一樣：改一邊要改另一邊"
    assert "frontend/" not in "\n".join(l for l in web.read_text(encoding="utf-8").splitlines() if l.startswith("import"))
