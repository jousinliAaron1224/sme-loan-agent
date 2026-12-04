"""UI／UX 第七份（全流程刪說明小字，F-360～F-364）。一律離線、靜態檢查原始碼與資料檔。

編號照主代理更正：文件的 T-HN-247～250 改叫 T-HN-260～263。
- T-HN-260 盤點檔存在：docs/ui-text-inventory.md 涵蓋第 1 節每一頁；每條候選都標「刪」「留」或「待 Brian 決定」
  （其他區塊可能還在寫，標記先只檢查格式；本區「後台・登入、首頁外框、帳號、使用者選單與彈窗、個人帳戶」逐條嚴格檢查）。
- T-HN-261 必要揭露還在：官網企業貸款「核貸結果由本行授信人員審核決定」、財管「投資一定有風險」＋建議書 AI 聲明、
  行銷「拒收」、投研客戶版「投資一定有風險」＋報告 AI 聲明；以各模組既有的必要揭露清單為準，
  而且顯示過濾（display_text）不會把它們改掉。
- T-HN-262（後台補充）：F-362 負責的前端檔案（登入、帳號、使用者選單與彈窗、共用元件、個人銀行）
  含中文的字串不含第七份 T-HN-249 的禁用字。官網的部分在 test_uiux_seventh_web_scan.py。
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from app.display_text import display_body, display_text
from test_uiux_fifth_scan import _ui_strings

ROOT = Path(__file__).resolve().parents[2]
INV = ROOT / "docs" / "ui-text-inventory.md"
FRONT = ROOT / "frontend" / "src"

# ── T-HN-260 盤點檔 ──

# 第七份第 1 節的頁面 → 盤點檔裡要出現的字（任一個就算有區塊）
PAGES: dict[str, tuple[str, ...]] = {
    "官網首頁": ("官網",),
    "官網個人": ("個人",),
    "官網企業": ("企業端", "#/business"),
    "官網其他（AI 小幫手）": ("小幫手", "#/other"),
    "後台登入": ("登入",),
    "後台首頁": ("首頁",),
    "財管建議書": ("財管",),
    "授信報告": ("授信",),
    "企業端收件": ("收件",),
    "行銷企劃": ("行銷",),
    "法遵檢核": ("法遵",),
    "投研報告": ("投研",),
    "客服品質": ("客服",),
    "知識庫": ("知識庫",),
    "個人帳戶": ("個人帳戶",),
    "帳號管理": ("帳號管理", "帳號"),
    "使用者選單與彈窗": ("使用者選單",),
    "確認對話框": ("確認對話框",),
    "系統狀態": ("系統狀態",),
}
MARKS = ("刪", "留", "待 Brian 決定")
MY_SECTION = "## 後台・登入、首頁外框、帳號、使用者選單與彈窗、個人帳戶"


def _sections(text: str) -> dict[str, str]:
    out: dict[str, str] = {}
    cur = ""
    for line in text.splitlines():
        if line.startswith("## "):
            cur = line.strip()
            out[cur] = ""
        elif cur:
            out[cur] += line + "\n"
    return out


def test_t_hn_260_inventory_exists_and_covers_pages():
    assert INV.is_file(), "docs/ui-text-inventory.md 不存在"
    text = INV.read_text(encoding="utf-8")
    missing = [p for p, keys in PAGES.items() if not any(k in text for k in keys)]
    assert not missing, f"盤點檔缺少這些頁面的區塊：{missing}"
    heads = [h for h in _sections(text)]
    assert any(h.startswith("## 官網") for h in heads), "缺官網的區塊"
    assert any(h.startswith("## 後台") for h in heads), "缺後台的區塊"


def test_t_hn_260_every_candidate_marked():
    """官網／後台各區：候選行都要有判斷欄（格式檢查；其他區塊可能還在寫、寫法也可能是表格）。
    - 清單行（「- 」開頭、有「›」）：最後一段要有字；
    - 表格行（「|」開頭）：至少 4 欄、最後一欄要有字（表頭與分隔線不算）。"""
    secs = _sections(INV.read_text(encoding="utf-8"))
    bad = []
    for head, body in secs.items():
        if not (head.startswith("## 官網") or head.startswith("## 後台")):
            continue
        for line in body.splitlines():
            ln = line.strip()
            if ln.startswith("- ") and "›" in ln:
                if not ln.rsplit("›", 1)[-1].strip():
                    bad.append(f"{head}：{ln[:80]}")
            elif ln.startswith("|"):
                cells = [c.strip() for c in ln.strip("|").split("|")]
                if set("".join(cells)) <= set("-: ") or "判斷" in cells[-1]:
                    continue  # 分隔線、表頭
                if len(cells) < 4 or not cells[-1]:
                    bad.append(f"{head}：{ln[:80]}")
    assert not bad, "這些候選沒有判斷：\n" + "\n".join(bad)


def test_t_hn_260_my_section_strict():
    """本區（F-362）逐條：頁面 › 步驟 › 文字 › 字級／顏色 › 判斷，判斷以刪／留／待 Brian 決定開頭。"""
    secs = _sections(INV.read_text(encoding="utf-8"))
    body = secs.get(MY_SECTION, "")
    rows = [ln for ln in body.splitlines() if ln.startswith("- ")]
    assert len(rows) >= 30, "本區候選太少，盤點可能沒寫進去"
    for ln in rows:
        parts = [p.strip() for p in ln[2:].split("›")]
        assert len(parts) >= 4, f"格式不對：{ln}"
        assert parts[-1].startswith(MARKS), f"判斷沒以刪／留／待 Brian 決定開頭：{ln}"


# ── T-HN-261 必要揭露還在 ──

def _json(rel: str) -> dict:
    return json.loads((ROOT / rel).read_text(encoding="utf-8"))


def _kept(text: str) -> None:
    """顯示過濾不能動到法規揭露"""
    assert display_text(text) == text, f"顯示過濾改到了必要揭露：{text}"
    assert display_body(text) == text, f"顯示過濾改到了必要揭露：{text}"


def test_t_hn_261_enterprise_loan_disclosure():
    src = (ROOT / "backend/app/partner/modules/sme_loan/service.py").read_text(encoding="utf-8")
    phrase = "核貸結果由本行授信人員審核決定"
    assert phrase in src
    _kept(phrase)


def test_t_hn_261_wealth_disclosures():
    req = {d["id"]: d for d in _json("data/wealth/policy.json")["required_disclosures"]}
    assert "投資一定有風險" in req["standard"]["text"]
    assert req["standard"]["when"] == "always"
    assert "AI" in req["ai"]["text"] and req["ai"]["when"] == "always"
    for d in req.values():
        _kept(d["text"])
    # 合規規則照樣讀這份清單
    comp = (ROOT / "backend/app/wealth/compliance.py").read_text(encoding="utf-8")
    assert "required_disclosures" in comp
    # 後台列印頁尾的 AI 聲明句還在（F-362 只拿掉「虛構」字樣）
    panel = (FRONT / "components/ProposalPanel.tsx").read_text(encoding="utf-8")
    assert "本建議書由 AI 輔助產生，經理財專員審閱" in panel
    assert "本授信報告由 AI 輔助產生，經 RM 審閱" in panel


def test_t_hn_261_marketing_opt_out():
    pol = _json("data/marketing/policy_marketing.json")
    assert "拒收" in pol["opt_out_keywords"]
    assert "拒收" in pol["opt_out_text"]["sms"]
    assert "拒收" in pol["opt_out_text"]["line"]
    for t in list(pol["opt_out_text"].values()) + list(pol["opt_out_keywords"]):
        _kept(t)
    rules = (ROOT / "backend/app/marketing/copy_rules.py").read_text(encoding="utf-8")
    assert "opt_out_text" in rules and "opt_out_keywords" in rules


def test_t_hn_261_research_client_disclosures():
    pol = _json("data/research/policy_research.json")
    client = [d["text"] for d in pol["client_required_disclaimers"]]
    assert any("投資一定有風險" in t for t in client)
    internal = {d["id"]: d["text"] for d in pol["required_disclaimers"]}
    assert "AI" in internal["ai"]
    for t in client + list(internal.values()):
        _kept(t)
    store = (ROOT / "backend/app/research/store.py").read_text(encoding="utf-8")
    assert "client_required_disclaimers" in store and "required_disclaimers" in store


# ── T-HN-262（後台補充）：F-362 負責的前端檔案 ──

BANNED = ["示範", "模擬", "虛構", "黑客松", "mock", "AI 做了什麼", "不能往下", "綠燈", "黃燈", "紅燈"]
# 內容本身的金融用語（同第五份 T-HN-242 的 ALLOW）
ALLOW = ["模擬次數"]
_CJK = re.compile(r"[一-鿿]")


def _my_files() -> list[Path]:
    files = sorted((FRONT / "auth").rglob("*.ts*"))
    files += [p for p in sorted((FRONT / "components").rglob("*.ts*")) if p.name != "KnowledgePanel.tsx"]
    files += [FRONT / n for n in ("WorkbenchPage.tsx", "App.tsx", "router.ts", "shell/AppShell.tsx", "shell/ErrorBoundary.tsx")]
    return files


@pytest.mark.parametrize("path", _my_files(), ids=lambda p: p.relative_to(FRONT).as_posix())
def test_t_hn_262_staff_shell_no_banned_words(path: Path):
    hits = []
    for s in _ui_strings(path):
        if not _CJK.search(s):
            continue  # 程式用字串（例如 provider === "mock"）不是畫面文字
        t = s
        for a in ALLOW:
            t = t.replace(a, "")
        t = re.sub(r"FAKE-[A-Za-z0-9_*\-]+", "", t)
        found = [w for w in BANNED if w in t]
        if found:
            hits.append(f"{s[:80]} → {found}")
    assert not hits, "\n".join(hits)
