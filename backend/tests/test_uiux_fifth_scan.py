"""UI／UX 第五份（全後台精簡）的共用測試與全頁掃描。一律離線（mock）。

編號照主代理更正：第五份的 T-HN-236 改叫 T-HN-259（跟 test_intake.py 撞號）；T-HN-237～242 照舊。
- T-HN-239 名稱過濾：frontend/src/lib/displayText.ts 與 backend/app/display_text.py 跑同一組案例
- T-HN-259 下一步不卡住（財管、授信；其他模組的代理把自己的 FLOW 加進 WALKS）
- T-HN-237 全部採用建議（授信疑點；其他模組自己補）
- T-HN-238 最後關卡（財管：合規仍有 BLOCK 時送出被擋，一句中文＋前往處理）
- T-HN-242 全頁掃描：
  (a) 前端原始碼：SCAN_DIRS 裡的 .tsx／.ts 字串不含禁用字（註解不算）；
  (b) 後端送到畫面的文字：WALKS 裡每個模組從第 1 步一路按「下一步」走到最後一步，每一步的狀態
      （標題、摘要、元件、對話、停止原因、未處理彙總）經過顯示過濾後不含禁用字。
  其他模組代理：把自己的前端資料夾加進 SCAN_DIRS、FLOW 加進 WALKS（模組名, import 路徑, 案件, 使用者）。
"""
from __future__ import annotations

import importlib
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from app.display_text import display_body, display_name, display_text, hidden_line
from app.guided import engine

ROOT = Path(__file__).resolve().parents[2]
FRONT = ROOT / "frontend" / "src"

# ── T-HN-239 名稱過濾 ──
NAME_CASES = [
    ("匠心木作家具行（虛構）", "匠心木作家具行"),
    ("王建民(虛構)", "王建民"),
    ("示範銀行", "本行"),
    ("示範全球投資等級債券基金", "全球投資等級債券基金"),
    ("上次面談紀錄 2026-10（虛構）", "上次面談紀錄 2026-10"),
    ("修改後同意（CP-005）・示範模式模擬", "修改後同意（CP-005）"),
    ("王建民", "王建民"),
    ("FAKE-ID-*****32", "FAKE-ID-*****32"),
    ("台積電", "台積電"),
]
BODY_CASE = ("# 標題\n> 本文件為黑客松示範用虛構資料，與任何真實機構無關。\n模擬資料（虛構）\n本文是示範銀行整理的內容\n第二行",
             "# 標題\n本文是本行整理的內容\n第二行")


@pytest.mark.parametrize("raw,want", NAME_CASES)
def test_T_HN_239_display_name_python(raw, want):
    assert display_name(raw) == want


def test_T_HN_239_display_body_python():
    assert display_body(BODY_CASE[0]) == BODY_CASE[1]
    assert hidden_line("> 本文件為黑客松示範用虛構資料") and hidden_line("模擬資料") and not hidden_line("本行內規")


@pytest.mark.skipif(not shutil.which("node"), reason="沒有 node")
def test_T_HN_239_display_text_ts_same_rules(tmp_path):
    """前端 displayText.ts 跑同一組案例（node 24 直接執行 TypeScript）。"""
    src = (FRONT / "lib" / "displayText.ts").read_text(encoding="utf-8")
    script = tmp_path / "check.ts"
    script.write_text(src + "\nconst cases = " + json.dumps(NAME_CASES, ensure_ascii=False) + ";\n"
                      "const body = " + json.dumps(list(BODY_CASE), ensure_ascii=False) + ";\n"
                      "const bad = cases.filter(([a, b]) => displayName(a) !== b).map(([a]) => [a, displayName(a)]);\n"
                      "if (displayBody(body[0]) !== body[1]) bad.push(['body', displayBody(body[0])]);\n"
                      "console.log(JSON.stringify(bad));\n", encoding="utf-8")
    out = subprocess.run(["node", "--experimental-strip-types", "--no-warnings", str(script)],
                         capture_output=True, text=True, timeout=60)
    if out.returncode != 0 and "strip-types" in out.stderr:
        pytest.skip("node 不支援直接執行 TypeScript")
    assert out.returncode == 0, out.stderr
    assert json.loads(out.stdout.strip().splitlines()[-1]) == []


# ── 禁用字（T-HN-242）──
BANNED = ["示範", "模擬", "虛構", "黑客松", "mock", "AI 做了什麼", "不能往下", "依據", "R-CP", "R-W", "R-RS", "R-QA", "QF-"]
# 屬於內容本身的金融用語，不是「這是假資料」的標示（記進 PROGRESS）：
ALLOW = ["模擬的壓力情境", "模擬的市場大跌情境", "要註明是模擬資料",
         "蒙地卡羅模擬", "模擬次數"]


def banned_in(text: str) -> list[str]:
    t = text
    for a in ALLOW:
        t = t.replace(a, "")
    t = re.sub(r"FAKE-[A-Za-z0-9_*\-]+", "", t)
    return [w for w in BANNED if w in t]


# (a) 前端原始碼：其他模組代理把自己的資料夾加進來
SCAN_DIRS = ["guided", "wealth", "credit", "shell", "lib"]
# 只給管理員／開發者看的檔案或 classic 舊畫面（不在 T-HN-242 的頁面清單）
SKIP_FILES = {"lib/displayText.ts"}
_STR = re.compile(r'"((?:[^"\\\n]|\\.)*)"|\'((?:[^\'\\\n]|\\.)*)\'|`((?:[^`\\]|\\.)*)`|>([^<>{}\n]+)<')


def _strip_comments(src: str) -> str:
    src = re.sub(r"/\*.*?\*/", "", src, flags=re.S)
    src = re.sub(r"\{/\*.*?\*/\}", "", src, flags=re.S)
    return "\n".join(re.sub(r"(^|\s)//.*$", "", line) for line in src.splitlines())


def _ui_strings(path: Path) -> list[str]:
    src = _strip_comments(path.read_text(encoding="utf-8"))
    out = []
    for m in _STR.finditer(src):
        s = next(g for g in m.groups() if g is not None)
        if s.strip():
            out.append(s)
    return out


def _frontend_hits() -> list[tuple[str, str, list[str]]]:
    hits = []
    for d in SCAN_DIRS:
        for p in sorted((FRONT / d).rglob("*.ts*")):
            rel = p.relative_to(FRONT).as_posix()
            if rel in SKIP_FILES:
                continue
            for s in _ui_strings(p):
                # 程式用的比對字（例如 mode === "mock"、className）不算畫面文字：只看含中文或空白的字串
                if not re.search(r"[一-鿿]", s):
                    continue
                bad = banned_in(s)
                if bad:
                    hits.append((rel, s[:60], bad))
    return hits


def test_T_HN_242_frontend_source_has_no_banned_words():
    hits = _frontend_hits()
    assert not hits, "\n".join(f"{f}: {s} → {b}" for f, s, b in hits)


# (b) 後端送到畫面的文字：(模組, FLOW 的 import 路徑, 案件, 使用者)
# 「沒有就算不出下一步」的必選決定（不是未處理項目）：步驟 id → 先送的事件。財管的面談目的、選擇方案屬於這種（記進 PROGRESS）。
DECIDE: dict[str, dict[str, tuple[str, dict]]] = {
    "wealth": {"purpose": ("select", {"option": "退休提領", "step": "purpose"}),
               "plan": ("select", {"option": "方案二", "step": "plan"})},
}
WALKS = [
    ("wealth", "app.wealth.guided", "W001", {"user_id": "u-scan-advisor", "role": "advisor", "name": "周理專"}),
    ("credit", "app.credit.guided", "CR-001", {"user_id": "RM01", "role": "rm", "name": "陳經理"}),
]


@pytest.fixture
def g(client, no_network):
    engine.reset_all()
    yield
    engine.reset_all()


def _flow(path: str):
    return importlib.import_module(path).FLOW


def _send(flow, sid, user, event, value=None):
    out = list(engine.handle(flow, sid, user, event, value or {}))
    errors = [e["message"] for e in out if e["type"] == "error"]
    return next(e["state"] for e in out if e["type"] == "state"), errors


_NOT_SHOWN = {"key", "id", "component_id", "value", "event", "type", "step", "light", "status", "field"}


def _texts(obj) -> list[str]:
    """元件 data 裡會顯示的字（不含送回後端用的 key／id／value）。"""
    if isinstance(obj, str):
        return [obj]
    if isinstance(obj, list):
        return [t for x in obj for t in _texts(x)]
    if isinstance(obj, dict):
        return [t for k, v in obj.items() if k not in _NOT_SHOWN for t in _texts(v)]
    return []


def _visible(state: dict) -> str:
    """畫面看得到的文字（ai_did、basis 不上畫面；元件 data 整包算，比較嚴）。前端顯示時會過濾，所以這裡也先過濾。"""
    parts = [display_name(state.get("title", ""))]
    for st in state["steps"]:
        parts += [st["title"], st.get("summary") or "", st.get("stop_reason") or ""]
        parts += [a["label"] for a in st.get("stop_actions", [])]
        parts += [t["text"] for t in st.get("todo") or []]
        parts += _texts(st.get("components", []))
    for m in state["chat"]:
        parts.append(m["text"])
        parts += m.get("options", [])
    return display_body("\n".join(parts))


def _walk(flow, sid, user) -> list[dict]:
    """從第 1 步一路按「下一步」到最後一步；逐項處理的步驟不處理（F-350：不該卡住）。回傳每一步的狀態。"""
    s = engine.open_session(flow, sid, user).to_state()
    seen = [s]
    for _ in range(12):
        cur = next(x for x in s["steps"] if x["id"] == s["at"])
        if cur["final"]:
            break
        if cur["id"] in DECIDE.get(flow.module, {}):
            s, err = _send(flow, sid, user, *DECIDE[flow.module][cur["id"]])
            assert not err, err
            cur = next(x for x in s["steps"] if x["id"] == s["at"])
        assert cur["can_next"], f"{flow.module} {cur['title']}：下一步被停用"
        s, err = _send(flow, sid, user, "next")
        assert not err, (flow.module, cur["title"], err)
        seen.append(s)
    return seen


@pytest.mark.parametrize("module,path,sid,user", WALKS, ids=[w[0] for w in WALKS])
def test_T_HN_259_next_never_stuck(g, module, path, sid, user):
    states = _walk(_flow(path), sid, user)
    last = states[-1]
    final = next(x for x in last["steps"] if x["id"] == last["at"])
    assert final["final"], f"{module} 沒走到最後一步"


@pytest.mark.parametrize("module,path,sid,user", WALKS, ids=[w[0] for w in WALKS])
def test_T_HN_242_backend_screen_text(g, module, path, sid, user):
    hits = []
    for s in _walk(_flow(path), sid, user):
        bad = banned_in(_visible(s))
        if bad:
            hits.append((s["at"], bad))
    assert not hits, hits


def test_T_HN_259_credit_final_step_lists_todo(g):
    """授信：疑點沒回覆一路按下一步 → 最後一步列「疑點未確認」，每項有前往的步驟。"""
    _, path, sid, user = WALKS[1]
    last = _walk(_flow(path), sid, user)[-1]
    final = next(x for x in last["steps"] if x["id"] == last["at"])
    todo = final["todo"]
    assert any(t["step"] == "doubts" and not t["block"] for t in todo), todo


def test_T_HN_237_credit_accept_all(g):
    flow = _flow("app.credit.guided")
    user = WALKS[1][3]
    for _ in range(2):
        _send(flow, "CR-001", user, "next")
    s = engine.open_session(flow, "CR-001", user).to_state()
    st = next(x for x in s["steps"] if x["id"] == "doubts")
    assert s["at"] == "doubts" and st["bulk"]
    s, err = _send(flow, "CR-001", user, "accept_all")
    assert not err
    st = next(x for x in s["steps"] if x["id"] == "doubts")
    items = next(c for c in st["components"] if c["id"] == "doubts")["data"]["items"]
    assert items and all(q["answer"] for q in items) and not st["bulk"]


def test_T_HN_238_wealth_block_gate(g):
    """財管：合規仍有 BLOCK 時「送主管覆核」停用、送出回一句中文，最後一步有「前往處理」的步驟。"""
    flow = _flow("app.wealth.guided")
    user = WALKS[0][3]
    _walk(flow, "W001", user)
    sess = engine.open_session(flow, "W001", user)
    flow.accept_all("compliance", sess.ctx)
    sess.ctx["blocks"] = 1
    s = sess.to_state()
    final = next(x for x in s["steps"] if x["id"] == s["at"])
    assert final["final"] and not final["can_next"]
    assert any(t["block"] and t["step"] == "plan" and "必須修正" in t["text"] for t in final["todo"])
    sess.ctx["v"]["submit"]["confirmed"] = True
    _, err = _send(flow, "W001", user, "submit")
    assert err and "R-W" not in err[0]
