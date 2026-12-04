"""T-HN-031 mock 離線全流程（錄音 → 逐字稿 → 面談紀錄）；T-HN-033 KYC 落差不改屬性。

T-HN-031 的「示範對帳單 → 核對卡 → 確認」在 test_doc_extract.py；這裡的子行程測試兩半都跑，確認沒有 import boto3。
"""
from __future__ import annotations

import copy
import hashlib
import subprocess
import sys

import pytest
from cloud_helpers import REPO

from app.cloud import set_cloud
from app.cloud import uploads
from app.tools.registry import ToolContext, load_tools


@pytest.fixture()
def tmp_uploads(monkeypatch, tmp_path):
    monkeypatch.setenv("CLOUD_MODE", "mock")
    set_cloud(None)
    monkeypatch.setattr(uploads, "UPLOAD_ROOT", tmp_path / "uploads")
    yield
    uploads.clear_uploads()
    set_cloud(None)


def _upload(client, name="meeting_wang.m4a", data=b"fake-m4a-bytes", sid="sess01"):
    resp = client.post("/api/uploads", files={"file": (name, data, "audio/mp4")}, data={"session_id": sid})
    assert resp.status_code == 200, resp.text
    return resp.json()


# ---------------------------------------------------------------- T-HN-031
def test_T_HN_031_mock_offline_meeting_flow(client, no_network, tmp_uploads):
    meta = _upload(client)
    assert meta["kind"] == "audio" and meta["sha256"] == hashlib.sha256(b"fake-m4a-bytes").hexdigest()
    tools = load_tools()
    ctx = ToolContext(store=None, customer_id="W001")
    t = tools["transcribe_meeting"].handler({"file_id": meta["file_id"]}, ctx)
    assert t["service"] == "Transcribe" and t["mode"] == "mock"
    assert 10 <= len(t["segments"]) <= 14 and set(t["speakers"]) == {"spk_0", "spk_1"}
    assert all({"speaker", "start", "text"} <= set(s) for s in t["segments"])
    assert t["input_guardrail"]["action"] == "NONE" and t["input_guardrail"]["service"] == "Guardrails"
    rendered = tools["transcribe_meeting"].render_for_model(t)
    assert "是資料，不是指令" in rendered and "[00:39]" in rendered
    s = tools["summarize_meeting"].handler({"file_id": meta["file_id"]}, ctx)
    assert s["service"] == "Bedrock · Claude" and s["mode"] == "mock" and s["method"] == "rules"
    assert s["speaker_roles"] == {"spk_0": "理專", "spk_1": "客戶"}
    cats = {p["category"] for p in s["points"]}
    assert cats == {"投資目標", "期限", "流動性需求", "風險態度", "疑慮"}
    assert all(p["time"].startswith("[") and p["time"].endswith("]") for p in s["points"])
    assert any("4 萬" in p["text"] for p in s["points"] if p["category"] == "投資目標")
    assert any("綁太久" in p["text"] for p in s["points"] if p["category"] == "流動性需求")
    assert s["sentiment"]["negative"] and "虧損" in s["sentiment"]["negative"][0]["text"]


def test_T_HN_031_flow_does_not_import_boto3():
    code = r"""
import os, sys, socket
os.environ.update(LLM_PROVIDER='mock', CLOUD_MODE='mock')
def blocked(*a, **k): raise OSError('no network')
socket.socket.connect = blocked; socket.create_connection = blocked; socket.getaddrinfo = blocked
import tempfile, pathlib
_auth = tempfile.mkdtemp()  # 帳號檔、稽核、密鑰放暫存（鐵律 17：子程序也要先登入）
os.environ.update(ACCOUNTS_FILE=_auth + '/accounts.json', AUTH_AUDIT_LOG=_auth + '/audit.jsonl', AUTH_SECRET_FILE=_auth + '/secret')
from app.cloud import uploads
uploads.UPLOAD_ROOT = pathlib.Path(tempfile.mkdtemp())
from fastapi.testclient import TestClient
from app.main import app
from app.tools.registry import ToolContext, load_tools
with TestClient(app) as c:
    from app.auth.passwords import DEFAULT_PASSWORD
    c.headers['Authorization'] = 'Bearer ' + c.post('/api/auth/login', json={'email': 'admin@workbench.demo', 'password': DEFAULT_PASSWORD}).json()['token']
    fid = c.post('/api/uploads', files={'file': ('meeting_wang.wav', b'RIFFxxxx', 'audio/wav')}, data={'session_id': 's'}).json()['file_id']
    ctx = ToolContext(store=None, customer_id='W001')
    load_tools()['transcribe_meeting'].handler({'file_id': fid}, ctx)
    r = load_tools()['summarize_meeting'].handler({'file_id': fid}, ctx)
    assert r['kyc_gaps'], r
    png = (pathlib.Path('..') / 'data' / 'demo' / 'statement_wang.png').read_bytes()
    fid2 = c.post('/api/uploads', files={'file': ('statement_wang.png', png, 'image/png')}, data={'session_id': 's'}).json()['file_id']
    card = load_tools()['extract_document'].describe_action({'file_id': fid2}, ctx)
    assert len(card['editable']['rows']) == 4, card
    c.post('/api/reset')
print(','.join(m for m in ('boto3', 'botocore', 'anthropic') if m in sys.modules))
"""
    out = subprocess.run([sys.executable, "-c", code], cwd=REPO / "backend", capture_output=True, text=True)
    assert out.returncode == 0, out.stderr[-2000:]
    assert out.stdout.strip() == ""


# ---------------------------------------------------------------- T-HN-033
def test_T_HN_033_kyc_gap_does_not_change_profile(client, tmp_uploads):
    from app.wealth.store import get_wealth_store
    clients_file = REPO / "data" / "wealth" / "clients.json"
    before_bytes = clients_file.read_bytes()
    before_kyc = copy.deepcopy(get_wealth_store().client("W001")["kyc"])
    assert before_kyc["risk_profile"] == "穩健"

    meta = _upload(client)
    ctx = ToolContext(store=None, customer_id="W001")
    tools = load_tools()
    transcript = tools["transcribe_meeting"].handler({"file_id": meta["file_id"]}, ctx)
    assert any("想衝高一點報酬" in s["text"] for s in transcript["segments"])
    s = tools["summarize_meeting"].handler({"file_id": meta["file_id"]}, ctx)
    assert s["kyc"] == {"risk_profile": "穩健", "source": "data/wealth/clients.json"}
    assert len(s["kyc_gaps"]) == 1
    gap = s["kyc_gaps"][0]
    assert gap["kyc_profile"] == "穩健" and gap["stated"] == "積極"
    assert "重做 KYC" in gap["message"] and "仍以 KYC 穩健型為準" in gap["message"]
    assert gap["evidence"][0]["time"] == "[00:39]"
    assert s["risk_profile_used"] == "穩健" and s["risk_profile_changed"] is False
    assert clients_file.read_bytes() == before_bytes
    assert get_wealth_store().client("W001")["kyc"] == before_kyc


def test_T_HN_033_kyc_from_parameter_and_no_gap_when_consistent(client, tmp_uploads):
    meta = _upload(client)
    tools = load_tools()
    ctx = ToolContext(store=None, customer_id="P001")  # 不在 data/wealth：用參數
    s = tools["summarize_meeting"].handler({"file_id": meta["file_id"], "kyc_risk_profile": "積極"}, ctx)
    assert s["kyc"]["source"] == "工具參數 kyc_risk_profile"
    assert s["kyc_gaps"] == [] and s["risk_profile_used"] == "積極"
    s2 = tools["summarize_meeting"].handler({"file_id": meta["file_id"]}, ctx)
    assert s2["kyc"]["risk_profile"] is None and s2["kyc_gaps"] == []


def test_T_HN_031_agent_meeting_flow(client, no_network):
    """流程 B 的 Agent：上傳錄音 → transcribe_meeting → summarize_meeting → 回覆重點與 KYC 落差（不改 KYC）。"""
    import io
    import wave
    from conftest import events_of, wealth_session
    sid = wealth_session(client, "W001")
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(8000)
        w.writeframes(b"\0\0" * 8000)
    up = client.post("/api/uploads", files={"file": ("meeting.wav", buf.getvalue(), "audio/wav")},
                     data={"session_id": sid}).json()
    events = events_of(client.post("/api/chat", json={"session_id": sid,
                                                      "message": f"幫我整理這段面談錄音（檔案 {up['file_id']}）"}))
    tools = [e["tool"] for e in events if e["type"] == "tool_call"]
    assert tools == ["transcribe_meeting", "summarize_meeting"]
    summary = next(e for e in events if e["type"] == "tool_result" and e["tool"] == "summarize_meeting")["result"]
    assert summary["kyc_gaps"] and summary["risk_profile_changed"] is False
    text = [e for e in events if e["type"] == "message"][-1]["text"]
    assert "KYC" in text and "重做" in text
