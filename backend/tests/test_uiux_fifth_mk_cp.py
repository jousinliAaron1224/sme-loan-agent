"""UI／UX 第五份：行銷企劃（F-342～F-347）與法遵檢核（F-351）的後端部分。離線（mock）。

T-HN-254～258（行銷；第五份原編 231～235）、T-HN-259（原 236，下一步不卡住）、T-HN-237、238（全部採用建議／最後關卡）、T-HN-240（法遵文件正文過濾）。
畫面上的收合、點開等互動由瀏覽器驗收；這裡檢查後端送到畫面的資料與規則。
"""
import json
import re

import pytest

from app.compliance.guided import FLOW as CP_FLOW
from app.compliance.store import get_store
from app.display_text import display_body, display_text
from app.guided import engine
from app.marketing.guided import FLOW as MK_FLOW
from app.tools import marketing_workbench as mw

ADMIN = {"user_id": "admin", "role": "admin", "name": "管理員"}
PLANNER = {"user_id": "MK01", "role": "marketing_planner", "name": "行銷企劃"}
OFFICER = {"user_id": "CO01", "role": "compliance_officer", "name": "法遵專員"}

MK_BANNED = ("AI 做了什麼", "依據", "示範", "模擬", "CP-0", "人數", "預估，參考用", "（第 1 版）", "虛構", "mock")
CP_BANNED = ("示範", "模擬", "虛構", "黑客松", "R-CP", "不能往下", "貨架", "BLOCK", "WARN")


@pytest.fixture(autouse=True)
def fresh():
    engine.reset_all()
    mw.reset()
    get_store().reset()
    yield
    engine.reset_all()
    mw.reset()
    get_store().reset()


def ev(flow, sid, event, value=None, user=ADMIN):
    out = list(engine.handle(flow, sid, user, event, value))
    errors = [o["message"] for o in out if o["type"] == "error"]
    state = next(o["state"] for o in out if o["type"] == "state")
    return state, errors


def step(state, sid):
    return next(s for s in state["steps"] if s["id"] == sid)


def visible(state) -> str:
    """送到畫面的文字：標題、展開那一步的元件與摘要、對話（ai_did／basis 由共用元件決定不顯示，不算）。"""
    parts = [state["title"]]
    for s in state["steps"]:
        parts.append(s["summary"])
        if s["open"]:
            parts.append(json.dumps(s["components"], ensure_ascii=False))
            parts.append(json.dumps(s.get("todo") or [], ensure_ascii=False))
            parts.append(s.get("stop_reason") or "")
    parts += [m["text"] + " ".join(m["options"]) for m in state["chat"]]
    return "\n".join(parts)


def mk_walk(user=ADMIN):
    """只按「下一步」從步驟 1 走到步驟 6，回傳每一步的畫面文字。"""
    s = engine.open_session(MK_FLOW, "MK-001", user).to_state()
    seen = [visible(s)]
    for _ in range(5):
        s, err = ev(MK_FLOW, "MK-001", "next", user=user)
        assert not err, err
        seen.append(visible(s))
    return s, seen


# ── 行銷 ──

def test_T_HN_254_marketing_no_extra_text():
    s, seen = mk_walk()
    assert s["at"] == "dispatch"
    text = "\n".join(seen)
    for w in MK_BANNED:
        assert w not in text, w
    # 步驟 1 商機卡片：數字不帶「人數」小標籤
    engine.reset_all()
    s1 = engine.open_session(MK_FLOW, "MK-001", ADMIN).to_state()
    card = step(s1, "opportunity")["components"][0]["data"]["items"][0]
    assert card["nums"][0][0] == "" and card["nums"][0][1].endswith(" 人") and "light" not in card


def test_T_HN_255_marketing_options_and_next_only():
    s, seen = mk_walk()
    for m in s["chat"]:
        assert "採用" not in m["options"] and "確認" not in m["options"], m
    asks = [m for m in s["chat"] if m["step_id"] in ("goal", "audience")]
    assert asks and all(len(m["options"]) == 1 for m in asks)
    assert "可以直接按下一步" in asks[0]["text"]
    assert s["at"] == "dispatch"  # 只按「下一步」走到最後一步


def test_T_HN_256_257_marketing_copy_cards():
    engine.open_session(MK_FLOW, "MK-001", ADMIN)
    for _ in range(3):
        s, err = ev(MK_FLOW, "MK-001", "next")
        assert not err, err
    assert s["at"] == "copy"
    comp = step(s, "copy")["components"][0]
    items = comp["data"]["items"]
    assert [it["title"] for it in items] == ["理專話術", "LINE", "簡訊", "EDM"]
    assert all(it["fold"] and it["passed"] and not it["disabled"] for it in items)
    assert comp["data"]["select_label"] == "選為主打"
    assert items[0]["badge"] == "主打" and comp["data"]["value"] == "advisor"  # 主打預設第一個預檢通過的通路
    for it in items:
        assert it["nums"][0][1].endswith(" 字") and it["nums"][1][1] == "法遵預檢通過"
        body = it["lines"][0]
        assert "示範銀行" not in body and "【" not in body
        assert re.search(r"拒收|取消訂閱|停止聯繫", body), body
    # 範本本身（資料）也不含「示範銀行」，法遵預檢照舊全部通過
    camp = mw.campaign("MK-001")
    for ch, c in camp.copies.items():
        assert "示範銀行" not in c.text and not c.text.startswith("【"), c.text
        assert c.passed and mw.precheck(ch, c.text)["ok"], (ch, c.text)


def test_T_HN_258_marketing_review_list():
    engine.open_session(MK_FLOW, "MK-001", ADMIN)
    for _ in range(4):
        s, err = ev(MK_FLOW, "MK-001", "next")
        assert not err, err
    assert s["at"] == "approval"
    rows = step(s, "approval")["components"][0]["data"]["items"]
    assert [r["label"] for r in rows][0] == "法遵檢核" and rows[-1]["label"] == "主管核准"
    assert all("text" not in r for r in rows)  # 只有狀態詞＋項目名稱
    todo = [r for r in rows if r["light"] != "green"]
    assert todo and all(r.get("detail") and r["action"]["label"] == "前往修改" for r in todo)
    assert all("detail" not in r for r in rows if r["light"] == "green")  # 「正常」點了沒有反應
    assert "CP-0" not in json.dumps(rows, ensure_ascii=False)
    recap = s["chat"][-1]["text"]
    assert "主打通路為理專話術，已送法遵與主管審核。" in recap and "法遵結論：修改後同意。" in recap


def test_T_HN_259_238_marketing_gates():
    engine.open_session(MK_FLOW, "MK-001", PLANNER)
    for _ in range(3):
        ev(MK_FLOW, "MK-001", "next", user=PLANNER)
    camp = mw.campaign("MK-001")
    camp.copies["line"].passed = False
    s, err = ev(MK_FLOW, "MK-001", "select", {"component_id": "copies", "value": "line"}, user=PLANNER)
    assert err and "預檢未通過" in err[0]  # 預檢沒通過的文案不能選主打
    line = next(it for it in step(s, "copy")["components"][0]["data"]["items"] if it["id"] == "line")
    assert line["disabled"] and line["nums"][1][1] == "法遵預檢未通過"
    camp.copies["line"].passed = True
    # 行銷專員沒有核准權限：中間步驟照樣可以前進，派發（最後一步）才擋
    s, err = ev(MK_FLOW, "MK-001", "next", user=PLANNER)
    assert not err and s["at"] == "approval" and step(s, "approval")["can_next"]
    s, err = ev(MK_FLOW, "MK-001", "next", user=PLANNER)
    assert not err and s["at"] == "dispatch" and not step(s, "dispatch")["can_next"]
    assert any(t["block"] for t in step(s, "dispatch")["todo"])
    s, err = ev(MK_FLOW, "MK-001", "submit", user=PLANNER)
    assert err and camp.status != "dispatched"


# ── 法遵 ──

def test_T_HN_259_237_compliance_next_and_accept_all():
    cid = "CP-001"
    engine.open_session(CP_FLOW, cid, OFFICER)
    s, err = ev(CP_FLOW, cid, "next", user=OFFICER)
    assert not err and s["at"] == "findings"
    f = step(s, "findings")
    assert f["can_next"] and f["bulk"]  # 有未處理項目也可以按「下一步」；上方有「全部採用建議」
    d = f["components"][0]["data"]
    assert d["title"] == "計價幣別寫錯：文件寫台幣，商品是美元" and "quote" not in d and "light" not in d
    # 未處理就往下走 → 最後一步列出未處理的項目、不擋送出
    for _ in range(3):
        s, err = ev(CP_FLOW, cid, "next", user=OFFICER)
        assert not err, err
    op = step(s, "opinion")
    assert len(op["todo"]) == 10 and all(t["step"] == "findings" and not t["block"] for t in op["todo"])
    assert op["can_next"]
    # 回去按「全部採用建議」→ 10 項都已處理
    ev(CP_FLOW, cid, "goto", {"step": "findings"}, user=OFFICER)
    s, err = ev(CP_FLOW, cid, "accept_all", user=OFFICER)
    assert not err
    case = get_store().case(cid)
    assert len(case.findings) == 10 and all(x.decision != "pending" for x in case.findings)
    assert not step(s, "findings")["bulk"]
    seen = [visible(s)]
    for _ in range(3):
        s, err = ev(CP_FLOW, cid, "next", user=OFFICER)
        assert not err, err
        seen.append(visible(s))
    # v2 重跑檢查後只剩 R-CP05 提醒（WARN）：列在待處理、不擋送出，結論「修改後同意」（同舊流程）
    assert case.opinion.block_count == 0 and case.opinion.suggested == "conditional"
    assert not any(t["block"] for t in step(s, "opinion")["todo"]) and step(s, "opinion")["can_next"]
    s, err = ev(CP_FLOW, cid, "submit", user=OFFICER)
    assert not err and s["stage"] == "submitted" and case.status == "awaiting_sign"
    text = "\n".join(seen + [visible(s)])
    for w in CP_BANNED:
        assert w not in text, w


def test_T_HN_237_compliance_bulk_via_finding_component():
    cid = "CP-001"
    engine.open_session(CP_FLOW, cid, OFFICER)
    ev(CP_FLOW, cid, "next", user=OFFICER)
    s, err = ev(CP_FLOW, cid, "accept", {"component_id": "finding", "key": "__all__"}, user=OFFICER)
    assert not err
    assert all(x.decision != "pending" for x in get_store().case(cid).findings)


def test_T_HN_240_compliance_document_text_filter():
    """中間文件正文（前端 displayBody，同一份規則在 app/display_text.py）：沒有模擬資料、虛構、黑客松；標色片段都找得到。"""
    cid = "CP-001"
    engine.open_session(CP_FLOW, cid, OFFICER)
    ev(CP_FLOW, cid, "next", user=OFFICER)
    case = get_store().case(cid)
    pages = case.current().pages
    assert any("模擬資料" in p for p in pages)  # 資料照舊標示
    shown = [display_body(p) for p in pages]
    for p in shown:
        for w in ("模擬資料", "虛構", "黑客松", "示範"):
            assert w not in p, (w, p)
    norm = lambda t: re.sub(r"\s+", "", t)  # noqa: E731 前端 findRange 也忽略空白
    for f in case.findings:
        if not f.quote:
            continue
        page = shown[f.page - 1] if f.page else "\n".join(shown)
        assert norm(display_text(f.quote)) in norm(page), f.quote
