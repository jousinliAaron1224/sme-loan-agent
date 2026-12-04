"""F-31 文件判讀：T-HN-032 核對卡攔截（確認前不寫入、改過的值為準、取消不寫入）；T-HN-031 對帳單這一半（mock 離線）。"""
from __future__ import annotations

import pytest
from cloud_helpers import REPO

from app.cloud import set_cloud, uploads
from app.main import sessions
from conftest import events_of, wealth_session
from test_wealth_e2e import chat

STATEMENT = REPO / "data" / "demo" / "statement_wang.png"


@pytest.fixture()
def tmp_uploads(monkeypatch, tmp_path):
    monkeypatch.setenv("CLOUD_MODE", "mock")
    set_cloud(None)
    monkeypatch.setattr(uploads, "UPLOAD_ROOT", tmp_path / "uploads")
    yield
    uploads.clear_uploads()
    set_cloud(None)


def upload_statement(client, sid: str, name: str = "statement_wang.png", data: bytes | None = None) -> str:
    resp = client.post("/api/uploads", files={"file": (name, data or STATEMENT.read_bytes(), "image/png")},
                       data={"session_id": sid})
    assert resp.status_code == 200, resp.text
    return resp.json()["file_id"]


def ask_card(client):
    sid = wealth_session(client, "W001")
    fid = upload_statement(client, sid)
    events = chat(client, sid, f"幫我判讀這份文件（檔案 {fid}，statement_wang.png）")
    card = next(e for e in events if e["type"] == "confirmation_required")
    assert card["tool"] == "extract_document"
    return sid, fid, card


# ---------------------------------------------------------------- T-HN-031（對帳單 → 核對卡 → 確認）
def test_T_HN_031_statement_card_offline(client, no_network, tmp_uploads):
    sid, fid, card = ask_card(client)
    c = card["card"]
    assert c["title"] == "核對文件判讀結果" and c["notice"] == "請勿上傳真實個資"
    rows = c["editable"]["rows"]
    assert len(rows) == 4 and rows[0]["name"] == "示範單一國家新興股票基金"
    blurry = rows[1]
    assert blurry["market_value"] is None and blurry["confidence"] == "低"
    events = events_of(client.post(f"/api/actions/{card['action_id']}", json={"session_id": sid, "approve": True}))
    res = next(e for e in events if e["type"] == "tool_result" and e["tool"] == "extract_document")
    assert res["ok"] and res["result"]["status"] == "confirmed"
    assert "已寫入" in [e for e in events if e["type"] == "message"][-1]["text"]


# ---------------------------------------------------------------- T-HN-032
def test_T_HN_032_not_written_before_confirm(client, no_network, tmp_uploads):
    sid, fid, card = ask_card(client)
    s = sessions.get(sid)
    assert s.external_holdings == [], "按確認前不能寫進客戶資料"
    assert fid in s.doc_extractions  # 只有暫存


def test_T_HN_032_edited_values_win(client, no_network, tmp_uploads):
    sid, fid, card = ask_card(client)
    rows = [dict(r) for r in card["card"]["editable"]["rows"]]
    rows[1]["market_value"] = "1,200,000"  # 理專補上看不清楚的市值
    rows[0]["units"] = 150000              # 理專改單位數
    events = events_of(client.post(f"/api/actions/{card['action_id']}",
                                   json={"session_id": sid, "approve": True, "edits": {"rows": rows}}))
    res = next(e for e in events if e["type"] == "tool_result" and e["tool"] == "extract_document")["result"]
    assert res["edited"] is True
    held = sessions.get(sid).external_holdings
    assert held[1]["market_value"] == 1200000 and held[0]["units"] == 150000
    assert all(h["confirmed_by"] == "advisor" and h["file_id"] == fid for h in held)
    assert res["total_market_value_twd"] == 4000000 + 1200000 + 500000   # USD 那筆不算進台幣合計
    # 之後讀客戶資料會帶出確認過的他行部位
    from app.tools.registry import ToolContext, load_tools
    prof = load_tools()["get_client_profile"].handler({}, ToolContext(store=None, customer_id="W001", session=sessions.get(sid)))
    assert prof["external_holdings"][1]["market_value"] == 1200000


def test_T_HN_032_cancel_writes_nothing(client, no_network, tmp_uploads):
    sid, fid, card = ask_card(client)
    events = events_of(client.post(f"/api/actions/{card['action_id']}", json={"session_id": sid, "approve": False}))
    assert sessions.get(sid).external_holdings == []
    assert "沒有寫入" in [e for e in events if e["type"] == "message"][-1]["text"]


def test_T_HN_032_bad_number_rejected(client, no_network, tmp_uploads):
    sid, fid, card = ask_card(client)
    rows = [dict(r) for r in card["card"]["editable"]["rows"]]
    rows[2]["market_value"] = "五十萬"
    events = events_of(client.post(f"/api/actions/{card['action_id']}",
                                   json={"session_id": sid, "approve": True, "edits": {"rows": rows}}))
    res = next(e for e in events if e["type"] == "tool_result" and e["tool"] == "extract_document")
    assert not res["ok"] and sessions.get(sid).external_holdings == []


def test_T_HN_032_parse_rejects_non_json():
    from app.tools.extract_document import _parse
    with pytest.raises(ValueError):
        _parse("抱歉我看不清楚")
    r = _parse('```json\n{"holdings":[{"name":"A","units":"1,200","market_value":"糊掉","confidence":"高"}]}\n```')
    assert r["holdings"][0]["units"] == 1200 and r["holdings"][0]["market_value"] is None
    assert r["holdings"][0]["confidence"] == "低"
