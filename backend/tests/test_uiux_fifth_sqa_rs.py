"""UI／UX 第五份：客服品質（F-356 原 F-325、F-326～F-329）與投研報告（F-370～F-376，原文件 F-330～F-336）。一律離線（mock）。

測試 ID（編號更正）：文件的 T-HN-216～225 → T-HN-243～252；客服、投研部分的 T-HN-236／237 也在這裡。
後端狀態（步驟欄內容）用 API 驗；畫面上的元素（頁首、出處卡、編輯按鈕）用前端原始碼做靜態檢查，瀏覽器驗收記在 PROGRESS。
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from conftest import events_of, login_as
from app.guided import engine as gengine
from app.service_qa.store import reset_store

REPO = Path(__file__).resolve().parents[2]
FRONT = REPO / "frontend" / "src"
SQ = "/api/service_qa/guided/today"
RID = "RS-2026-11"
RS = f"/api/research/guided/{RID}"
SIDE_BANNED = ("不能往下", "AI 判讀", "沒有扣分，不需處理", "常見問題", "R-QA", "QF-", "R-RS", "規則檢查 第", "示範", "虛構", "模擬")


def _ev(client, base, event, value=None):
    events = events_of(client.post(f"{base}/event", json={"event": event, "value": value or {}}))
    state = next(e["state"] for e in events if e["type"] == "state")
    return state, [e["message"] for e in events if e["type"] == "error"]


def _open(state):
    return next(s for s in state["steps"] if s["open"])


def _comp(state, cid):
    return next(c for c in _open(state)["components"] if c["id"] == cid)


def _side_text(state) -> str:
    """右側步驟欄看得到的內容：步驟標題、摘要、元件、待處理彙總（ai_did／basis 前端不畫，不算）。"""
    from app.display_text import display_text
    rows = [{k: s.get(k) for k in ("title", "summary", "components", "todo", "stop_reason")} for s in state["steps"]]
    return display_text(json.dumps(rows, ensure_ascii=False))   # 共用元件顯示前都經 displayText（F-349）


def _code(path: Path) -> str:
    """前端原始碼去掉 // 註解（只檢查會畫出來的程式）。"""
    return "\n".join(ln for ln in path.read_text(encoding="utf-8").splitlines() if not ln.lstrip().startswith("//"))


# ════════════════════════════════════════ 客服品質
@pytest.fixture()
def sq(client):
    gengine.reset_all()
    reset_store()
    login_as(client, "SQ01")
    yield client
    gengine.reset_all()
    reset_store()


def _sq_to_pending(c):
    c.get(SQ)
    s, err = _ev(c, SQ, "next")
    assert not err and s["at"] == "pending"
    return s


def test_T_HN_243_service_qa_side_panel_has_no_extra(sq):
    """T-HN-243（原 216）：步驟 1～5 的步驟欄沒有「不能往下」「AI 判讀」「沒有扣分，不需處理」「常見問題」、規則代碼；沒有燈號圓點。"""
    seen = [_side_text(sq.get(SQ).json())]
    s = _sq_to_pending(sq)
    seen.append(_side_text(s))
    assert all("light" not in it for it in _comp(s, "pending")["data"]["items"])
    s, _ = _ev(sq, SQ, "next")
    seen.append(_side_text(s))
    s, _ = _ev(sq, SQ, "accept_all")
    s, _ = _ev(sq, SQ, "next")
    seen.append(_side_text(s))
    s, _ = _ev(sq, SQ, "next")
    assert s["at"] == "daily"
    seen.append(_side_text(s))
    text = "\n".join(seen)
    for bad in SIDE_BANNED:
        assert bad not in text, bad
    for b in [st["basis"] for st in s["steps"]]:
        assert all(not x.get("code") for x in b)


def test_T_HN_244_pending_cards_fold(sq):
    """T-HN-244（原 217）：卡片平常只有通話名稱＋客服姓名；點 QA-03 展開分數、風險、問題，中間切到 QA-03；再點收起；點另一張前一張收起。"""
    s = _sq_to_pending(sq)
    items = _comp(s, "pending")["data"]["items"]
    assert [i["id"] for i in items] == ["QA-02", "QA-03", "QA-04", "QA-05", "QA-06"]
    assert all(not i.get("lines") and not i.get("nums") for i in items)
    qa03 = next(i for i in items if i["id"] == "QA-03")
    assert "定存解約" in qa03["title"] and "張雅婷" in qa03["title"]
    s, _ = _ev(sq, SQ, "select", {"component_id": "pending", "value": "QA-03"})
    d = _comp(s, "pending")["data"]
    assert d["value"] == "QA-03"          # 前端 pointer() 依 value 把中間切到 QA-03
    opened = [i for i in d["items"] if i.get("lines")]
    assert [i["id"] for i in opened] == ["QA-03"]
    detail = " ".join(opened[0]["lines"])
    assert "分數 60 分" in detail and "風險" in detail and "不當推銷（" in detail
    assert [i["id"] for i in d["items"]] == ["QA-02", "QA-03", "QA-04", "QA-05", "QA-06"]   # 點了不跳位
    s, _ = _ev(sq, SQ, "select", {"component_id": "pending", "value": "QA-03"})
    assert not any(i.get("lines") for i in _comp(s, "pending")["data"]["items"])   # 再點收起
    _ev(sq, SQ, "select", {"component_id": "pending", "value": "QA-03"})
    s, _ = _ev(sq, SQ, "select", {"component_id": "pending", "value": "QA-04"})
    assert [i["id"] for i in _comp(s, "pending")["data"]["items"] if i.get("lines")] == ["QA-04"]
    normal = _comp(s, "normal")["data"]["items"]
    assert normal == [{"label": "1 通", "light": "green"}]   # 前端畫成「正常 1 通」


def test_T_HN_245_handle_card(sq):
    """T-HN-245（原 218）：逐通處理有通話名稱、客服姓名、問題、建議改法、三個按鈕、全部採用建議；沒有原文框；下一步可按。"""
    _sq_to_pending(sq)
    _ev(sq, SQ, "select", {"component_id": "pending", "value": "QA-03"})
    s, _ = _ev(sq, SQ, "next")
    st = _open(s)
    d = _comp(s, "handle")["data"]
    assert d["key"] == "QA-03"
    assert "定存解約" in d["title"] and "張雅婷" in d["title"] and "不當推銷（" in d["title"]
    assert d["title"].count("不當推銷") == 1                       # 標題不重複
    assert d["suggestion"] and d["actions"] == ["送輔導", "轉法遵", "不處理"]
    assert not d.get("quote") and not d.get("light")
    assert st["bulk"] is True and st["can_next"] is True


def test_T_HN_246_daily_summary(sq):
    """T-HN-246（原 219）：今日摘要每格只有標題＋數字；沒有「通過」「常見問題」。"""
    _sq_to_pending(sq)
    _ev(sq, SQ, "next")
    _ev(sq, SQ, "accept_all")
    _ev(sq, SQ, "next")
    s, _ = _ev(sq, SQ, "next")
    items = _comp(s, "daily")["data"]["items"]
    labels = [i[0] for i in items]
    for need in ("平均分數", "開場", "身分核對在先", "禁用語", "結尾", "不當推銷", "個資", "需回電", "輔導卡已送出"):
        assert need in labels, need
    assert all(len(i) == 2 for i in items)
    text = json.dumps(items, ensure_ascii=False)
    assert "通過" not in text and "常見問題" not in text
    assert next(i for i in items if i[0] == "平均分數")[1].endswith(" 分")


def test_T_HN_236_237_service_qa_next_and_accept_all(sq):
    """T-HN-236／237（客服部分）：逐通沒處理也能下一步，最後一步列出未處理；「全部採用建議」＝都送輔導，個別改過的不動。"""
    _sq_to_pending(sq)
    s, _ = _ev(sq, SQ, "next")
    s, err = _ev(sq, SQ, "next")                 # 一通都沒處理
    assert not err and s["at"] == "coaching"
    s, _ = _ev(sq, SQ, "next")
    assert s["at"] == "daily"
    todo = _open(s)["todo"]
    assert len(todo) == 5 and all(t["step"] == "handle" and not t["block"] for t in todo)
    assert _open(s)["can_next"]                  # 客服品質沒有送出關卡
    s, _ = _ev(sq, SQ, "goto", {"step": "handle"})
    s, _ = _ev(sq, SQ, "reject", {"component_id": "handle", "key": "QA-03", "value": "轉法遵"})
    s, _ = _ev(sq, SQ, "accept_all")
    from app.service_qa.guided import FLOW
    sess = gengine._SESSIONS[next(k for k in gengine._SESSIONS if k[0] == "service_qa")]
    assert sess.ctx["decisions"] == {"QA-02": "送輔導", "QA-03": "轉法遵", "QA-04": "送輔導", "QA-05": "送輔導", "QA-06": "送輔導"}
    assert _open(s)["bulk"] is False and FLOW.todo(sess.ctx) == []


def test_T_HN_356_transcript_and_empty_state_source():
    """F-356、F-329：逐字稿標籤不用規則代碼、情緒不標「示範」；中間空白狀態不放說明字。"""
    tr = _code(FRONT / "service_qa" / "CallTranscript.tsx")
    assert 'mark(r.time, "violation", r.rule_id)' not in tr and "・示範" not in tr
    g = _code(FRONT / "service_qa" / "guided.tsx")
    assert "品檢完成後，這裡顯示" not in g and "EmptyIcon" in g


# ════════════════════════════════════════ 投研報告
@pytest.fixture()
def rs(client, monkeypatch, tmp_path):
    from app import api_research
    from app.compliance import store as cstore
    monkeypatch.setenv("COMPLIANCE_DIR", str(tmp_path / "compliance"))
    gengine.reset_all()
    api_research.reset()
    cstore.get_store()
    login_as(client, "RS01")
    yield client
    gengine.reset_all()
    api_research.reset()


AGENT_VIEWS = {"ig_bond": "加碼", "em_equity": "減碼"}


def _rs_to_draft(c):
    import re
    s = c.get(RS).json()
    assert _comp(s, "highlights")["data"]["label"] == "選本月重點（可多選）"
    opts = _comp(s, "highlights")["data"]["options"]
    s, _ = _ev(c, RS, "select", {"component_id": "highlights", "key": "highlights", "value": opts[:2]})
    s, err = _ev(c, RS, "next")
    assert not err and s["at"] == "views"
    for comp in _open(s)["components"]:
        if comp["id"].startswith("view-"):
            prev = re.search(r"上月(.+?)）", comp["data"]["label"]).group(1)
            v = AGENT_VIEWS.get(comp["data"]["key"], prev if prev in ("加碼", "中立", "減碼") else "中立")
            s, _ = _ev(c, RS, "select", {"component_id": comp["id"], "key": comp["data"]["key"], "value": v})
    s, err = _ev(c, RS, "next")
    assert not err and s["at"] == "draft", err
    return s


def test_T_HN_247_report_header_source():
    """T-HN-247（原 220）：頁首沒有 AI 說明框、沒有「RS-2026-11・理專版（內部）」；大標＋含「資料基準日」的副標。"""
    src = _code(FRONT / "research" / "ReportView.tsx")
    assert "rs-ai-note" not in src and "理專版（內部）" not in src and "rs-cover-id" not in src
    assert "資料基準日 ${report.as_of}" in src and "<h2>" in src
    css = (FRONT / "research" / "research.css").read_text(encoding="utf-8")
    assert ".rs-cover h2 { font-size: 28px" in css and ".rs-cover-sub { font-size: 16px" in css


def test_T_HN_248_sources_hidden_but_kept(rs):
    """T-HN-248（原 221）：畫面不畫出處代碼與「沒有出處」（滑過才有出處卡）；API 的 facts 仍有出處 ID。"""
    src = _code(FRONT / "research" / "ReportView.tsx")
    assert "沒有出處" not in src and "SourceChip" not in src and "rs-has-src" in src and "SourceCard" in src
    _rs_to_draft(rs)
    rep = rs.get(f"/api/research/reports/{RID}").json()
    assert rep["facts"]
    s1 = next(x for x in rep["sections"] if x["section_id"] == "s1")
    assert "[D-GL_IG" in s1["fact_text"]                   # 資料結構裡每句照樣有出處 ID


def test_T_HN_249_edit_button_source():
    """T-HN-249（原 222）：每段一顆「編輯」；編輯中事實唯讀、觀點可輸入；取消／請 AI 重寫／儲存；儲存後重跑檢查。"""
    src = _code(FRONT / "research" / "ReportView.tsx")
    assert ">編輯<" in src and "重寫這段" not in src and "改觀點" not in src
    assert "事實（程式產生，不能改數字）" in src and "<textarea" in src
    for b in (">取消<", ">請 AI 重寫<", '"儲存"'):
        assert b in src, b
    g = (FRONT / "research" / "guided.tsx").read_text(encoding="utf-8")
    assert "/check`" in g


def test_T_HN_250_no_file_path_in_report(rs):
    """T-HN-250（原 223）：報告全文（理專版、客戶版）不含 data/、.json、market_monthly；資料來源寫「本行月報酬資料」。"""
    s = _rs_to_draft(rs)
    s, _ = _ev(rs, RS, "next")
    s, _ = _ev(rs, RS, "accept_all")
    s, err = _ev(rs, RS, "next")
    assert not err and s["at"] == "client"
    rep = rs.get(f"/api/research/reports/{RID}").json()
    assert rep["client_sections"]
    text = json.dumps([[x["fact_text"], x["view_text"]] for x in rep["sections"] + rep["client_sections"]], ensure_ascii=False)
    for bad in ("data/", ".json", "market_monthly", "模擬資料", "虛構"):
        assert bad not in text, bad
    assert "本行月報酬資料" in text
    assert "本報告由 AI 輔助撰寫" in text                    # 封面與聲明的 AI 聲明句照留


def test_T_HN_251_252_research_side_panel_and_rs06(rs):
    """T-HN-251（原 224）：步驟 1～6 的步驟欄沒有「R-RS」「規則檢查 第」「不能往下」。
    T-HN-252（原 225）：R-RS06 嚴重度 INFO、起草「下一步」可按；mock 劇本 RS-2026-11 走到步驟 6。"""
    seen = [_side_text(rs.get(RS).json())]
    s = _rs_to_draft(rs)
    seen.append(_side_text(s))
    assert _open(s)["can_next"]
    items = _comp(s, "draft")["data"]["items"]
    assert items[0][0] == "已完成段落" and len(items) == 1
    from app.tools import research_workbench as rw
    r = rw.get_report(RID)
    rs06 = next(x for x in r.last_check["results"] if x["rule_id"] == "R-RS06")
    assert rs06["severity"] == "INFO"
    s, _ = _ev(rs, RS, "next")
    assert s["at"] == "review"
    seen.append(_side_text(s))
    d = _comp(s, "review")["data"]
    assert d["actions"] == ["已處理", "略過"] and d["title"][0] in "高中低" and not d.get("quote")
    s, err = _ev(rs, RS, "next")                 # 審稿意見沒處理也能下一步
    assert not err and s["at"] == "client"
    seen.append(_side_text(s))
    assert _comp(s, "client")["data"]["items"][0][1] in ("未送出", "審查中", "已核決")
    s, err = _ev(rs, RS, "next")
    assert not err and s["at"] == "publish"      # 走到步驟 6
    seen.append(_side_text(s))
    st = _open(s)
    assert st["status"] == "current" and st["can_next"]   # 只有 BLOCK 會擋
    texts = [t["text"] for t in st["todo"]]
    assert any(t.startswith("審稿意見") for t in texts) and any("法遵" in t for t in texts)
    assert not any(t["block"] for t in st["todo"])
    text = "\n".join(seen)
    for bad in ("R-RS", "規則檢查 第", "不能往下", "示範", "虛構", "模擬"):
        assert bad not in text, bad


def test_T_HN_252_rs06_rule_is_info():
    """T-HN-252：規則表裡 R-RS06 嚴重度 INFO；判斷邏輯照舊（只有 1 個證據 → fail，但不算 BLOCK）。"""
    from app.research import rules
    assert rules.RULES["R-RS06"][1] == "INFO"


def test_T_HN_237_research_accept_all_and_block_gate(rs):
    """T-HN-237（投研部分）：審稿意見「全部採用建議」＝都標已處理；送主管發布只被 BLOCK 擋（一句中文＋前往起草）。"""
    _rs_to_draft(rs)
    s, _ = _ev(rs, RS, "next")
    n = _comp(s, "review")["data"]["total"]
    s, _ = _ev(rs, RS, "accept_all")
    assert _comp(s, "review")["data"]["decision"] == "已處理" and _open(s)["bulk"] is False
    sess = gengine._SESSIONS[next(k for k in gengine._SESSIONS if k[0] == "research")]
    assert len(sess.ctx["review"]) == n and set(sess.ctx["review"].values()) == {"已處理"}
    # 模擬數字對不上資料：在第 2 段觀點區加一個新數字 → R-RS09 BLOCK → 最後一步擋送出
    from app.tools import research_workbench as rw
    r = rw.get_report(RID)
    s2 = r.section("s2")
    s2.view_text = s2.view_text + "我們預估明年報酬 37.5%。"
    rw.run_check(r, "advisor")
    _ev(rs, RS, "next")
    s, _ = _ev(rs, RS, "next")
    assert s["at"] == "publish"
    st = _open(s)
    blocks = [t for t in st["todo"] if t["block"]]
    assert blocks and blocks[0]["step"] == "draft" and "R-RS" not in blocks[0]["text"]
    assert st["can_next"] is False
    _, err = _ev(rs, RS, "submit")
    assert err
    # 起草步驟列出問題＋「前往該段」
    s, _ = _ev(rs, RS, "goto", {"step": "draft"})
    gotos = [c for c in _open(s)["components"] if c["id"].startswith("goto-")]
    assert gotos and any(c["data"]["section_id"] == "s2" for c in gotos)
    g = next(c for c in gotos if c["data"]["section_id"] == "s2")
    s, _ = _ev(rs, RS, "select", {"component_id": g["id"], "key": "goto", "value": "前往該段"})
    assert next(c for c in _open(s)["components"] if c["id"] == g["id"])["data"]["value"] == "前往該段"
