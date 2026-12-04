"""T-HN-030 AWS 呼叫只經閘道；T-HN-038 AWS 失敗看得出來。"""
from __future__ import annotations

import re
import subprocess
import sys

import pytest
from cloud_helpers import REPO, StubbedClients, aws_cloud

from app.bank.store import BankError
from app.cloud import FALLBACK_LABEL, CloudError, CredentialsExpired, classify, set_cloud
from app.cloud import uploads
from test_gateway_only import AWS_SDK_PATTERN, tracked_code_files

AWS_SDK_ALLOWED = ("backend/app/llm/providers/", "backend/app/cloud/", "scripts/aws_", "backend/tests/")
MODEL_CALL = re.compile(r"\bconverse\b|converse_stream|invoke_model")


# ---------------------------------------------------------------- T-HN-030
def test_T_HN_030_boto3_only_in_gateways():
    offenders = [rel for rel in tracked_code_files()
                 if rel.endswith(".py") and not rel.startswith(AWS_SDK_ALLOWED)
                 and AWS_SDK_PATTERN.search((REPO / rel).read_text(encoding="utf-8", errors="ignore"))]
    assert not offenders, f"這些檔案繞過閘道直接 import boto3／botocore：{offenders}"


def test_T_HN_030_cloud_never_calls_models():
    files = sorted((REPO / "backend" / "app" / "cloud").glob("*.py"))
    assert files
    hits = [p.name for p in files if MODEL_CALL.search(p.read_text(encoding="utf-8"))]
    assert not hits, f"模型呼叫只能經過 LLM 閘道（鐵律 1），cloud 裡不能有：{hits}"


def test_T_HN_030_mock_cloud_does_not_import_boto3():
    code = ("import os, sys, io; os.environ['CLOUD_MODE']='mock'; os.environ['LLM_PROVIDER']='mock'; "
            "from app.cloud import get_cloud; c=get_cloud(); c.guardrails.check('保證獲利', 'OUTPUT'); "
            "c.status_report(refresh=True); "
            "print(','.join(m for m in ('boto3','botocore') if m in sys.modules))")
    out = subprocess.run([sys.executable, "-c", code], cwd=REPO / "backend", capture_output=True, text=True, check=True)
    assert out.stdout.strip() == ""


# ---------------------------------------------------------------- T-HN-038
@pytest.fixture()
def tmp_uploads(monkeypatch, tmp_path):
    monkeypatch.setattr(uploads, "UPLOAD_ROOT", tmp_path / "uploads")
    yield
    uploads.clear_uploads()
    set_cloud(None)


def _expired_transcribe(clients: StubbedClients, filename: str) -> None:
    s3 = clients.stub("s3")
    s3.add_response("put_object", {})
    clients.stub("transcribe").add_client_error("start_transcription_job", service_error_code="ExpiredTokenException",
                                                service_message="The security token included in the request is expired",
                                                http_status_code=400)
    s3.add_response("delete_object", {})
    s3.add_response("delete_object", {})


def test_T_HN_038_expired_credentials_use_fixture_with_label(tmp_path, tmp_uploads):
    import io
    clients = StubbedClients()
    cloud = aws_cloud(tmp_path, clients)
    _expired_transcribe(clients, "meeting_wang.m4a")
    meta = uploads.get_upload(uploads.save_upload(io.BytesIO(b"fake audio"), "meeting_wang.m4a", "s1")["file_id"])
    result = cloud.transcribe.run(meta)
    assert result["fallback"] == FALLBACK_LABEL == "示範結果（AWS 呼叫失敗）"
    assert "憑證過期" in result["error"] and "ExpiredTokenException" in result["error"]
    assert result["segments"] and result["mode"] == "aws"
    status = cloud.status.get("transcribe")
    assert status["state"] == "expired" and status["light"] == "red"
    clients.assert_done()


def test_T_HN_038_expired_without_fixture_raises_and_tool_reports(tmp_path, tmp_uploads):
    import io
    from app.tools.registry import ToolContext, load_tools
    clients = StubbedClients()
    cloud = aws_cloud(tmp_path, clients)
    set_cloud(cloud)
    _expired_transcribe(clients, "other.m4a")
    file_id = uploads.save_upload(io.BytesIO(b"fake audio"), "other_meeting.m4a", "s1")["file_id"]
    with pytest.raises(CloudError) as exc:
        cloud.transcribe.run(uploads.get_upload(file_id))
    assert exc.value.state == "expired"
    _expired_transcribe(clients, "other.m4a")
    with pytest.raises(BankError, match="憑證過期"):  # Agent 收到錯誤（Agent 迴圈把 BankError 回給模型與步驟面板）
        load_tools()["transcribe_meeting"].handler({"file_id": file_id}, ToolContext(store=None, customer_id="W001"))
    assert cloud.status.get("transcribe")["light"] == "red"


def test_T_HN_038_status_api_shows_red(client, tmp_path, tmp_uploads):
    clients = StubbedClients()
    cloud = aws_cloud(tmp_path, clients)
    set_cloud(cloud)
    clients.stub("bedrock-runtime").add_client_error("apply_guardrail", service_error_code="ExpiredTokenException",
                                                     http_status_code=400)
    result = cloud.guardrails.check("這檔基金保證獲利", "OUTPUT")
    assert result["fallback"] == FALLBACK_LABEL and "憑證過期" in result["error"]
    assert result["action"] == "GUARDRAIL_INTERVENED"  # 備援用離線規則照樣攔
    body = client.get("/api/cloud/status").json()
    states = {s["service"]: s for s in body["services"]}
    assert body["mode"] == "aws"
    assert states["guardrails"]["state"] == "expired" and states["guardrails"]["light"] == "red"
    clients.assert_done()


def test_T_HN_038_classify_errors():
    class Fake(Exception):
        def __init__(self, code):
            self.response = {"Error": {"Code": code, "Message": "m"}}
    assert isinstance(classify(Fake("ExpiredToken"), "S3"), CredentialsExpired)
    assert classify(Fake("AccessDeniedException"), "S3").state == "denied"
    assert classify(type("NoCredentialsError", (Exception,), {})(), "S3").state == "not_configured"
    assert classify(Fake("Throttling"), "S3").state == "error"
