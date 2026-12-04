"""T-HN-035 S3 私有（aws_setup.py）；T-HN-036 設定檢查不印值（aws_check.py）。全部用 Stubber，不連 AWS。"""
from __future__ import annotations

import importlib.util
import re

import pytest
from botocore.stub import ANY
from cloud_helpers import REPO, StubbedClients

from app.cloud import guardrail_policy


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, REPO / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture()
def clean_env(monkeypatch):
    for name in ("CLOUD_MODE", "CLOUD_DISABLE", "S3_BUCKET", "BEDROCK_GUARDRAIL_ID", "BEDROCK_GUARDRAIL_VERSION"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("AWS_REGION", "us-east-1")


# ---------------------------------------------------------------- T-HN-035
ALL_TRUE = {"BlockPublicAcls": True, "IgnorePublicAcls": True, "BlockPublicPolicy": True, "RestrictPublicBuckets": True}


def _stub_bucket_security(s3, bucket):
    s3.add_response("put_public_access_block", {},
                    expected_params={"Bucket": bucket, "PublicAccessBlockConfiguration": ALL_TRUE})
    s3.add_response("put_bucket_encryption", {}, expected_params={"Bucket": bucket, "ServerSideEncryptionConfiguration": ANY})
    s3.add_response("put_bucket_lifecycle_configuration", {},
                    expected_params={"Bucket": bucket, "LifecycleConfiguration": ANY})


def test_T_HN_035_setup_creates_private_bucket_and_guardrail(clean_env):
    setup = _load("aws_setup")
    clients = StubbedClients()
    clients.stub("sts").add_response("get_caller_identity", {"Account": "123456789012", "UserId": "u", "Arn": "arn:aws:iam::123456789012:user/x"})
    s3 = clients.stub("s3")
    s3.add_response("list_buckets", {"Buckets": [{"Name": "someone-else"}]})
    bucket = "banking-agent-hackathon-789012-ab12"
    s3.add_response("create_bucket", {}, expected_params={"Bucket": bucket, "ObjectOwnership": "BucketOwnerEnforced"})
    _stub_bucket_security(s3, bucket)
    bedrock = clients.stub("bedrock")
    bedrock.add_response("list_guardrails", {"guardrails": []})
    bedrock.add_response("create_guardrail", {"guardrailId": "gr123", "guardrailArn": "arn:aws:bedrock:us-east-1:123456789012:guardrail/gr123",
                                              "version": "DRAFT", "createdAt": "2026-12-04T00:00:00Z"},
                         expected_params=guardrail_policy.guardrail_request("us-east-1"))
    bedrock.add_response("get_guardrail", {"name": "n", "guardrailId": "gr123", "guardrailArn": "arn:aws:bedrock:us-east-1:123456789012:guardrail/gr123",
                                           "version": "DRAFT", "status": "READY", "createdAt": "2026-12-04T00:00:00Z",
                                           "updatedAt": "2026-12-04T00:00:00Z", "blockedInputMessaging": "x",
                                           "blockedOutputsMessaging": "x"})
    bedrock.add_response("create_guardrail_version", {"guardrailId": "gr123", "version": "1"})
    setup._random4 = lambda: "ab12"
    setup.load_env_file = lambda: []
    out: list[str] = []
    assert setup.main([], client_factory=clients, out=out.append) == 0
    clients.assert_done()
    text = "\n".join(out)
    assert f"S3_BUCKET={bucket}" in text and "BEDROCK_GUARDRAIL_ID=gr123" in text and "BEDROCK_GUARDRAIL_VERSION=1" in text
    lifecycle = setup.LIFECYCLE["Rules"][0]
    assert lifecycle["Status"] == "Enabled" and lifecycle["Expiration"] == {"Days": 1}
    assert setup.PUBLIC_ACCESS_BLOCK == ALL_TRUE


def test_T_HN_035_setup_is_rerunnable(clean_env):
    """已經有同前綴的 bucket：沿用，但封鎖公開存取等設定一樣重新套用。"""
    setup = _load("aws_setup")
    clients = StubbedClients()
    s3 = clients.stub("s3")
    s3.add_response("list_buckets", {"Buckets": [{"Name": "banking-agent-hackathon-789012-zz99"}]})
    name, created = setup.ensure_bucket(clients("s3"), "123456789012", "us-east-1")
    assert (name, created) == ("banking-agent-hackathon-789012-zz99", False)
    _stub_bucket_security(s3, name)
    setup.secure_bucket(clients("s3"), name)
    clients.assert_done()


def test_T_HN_035_no_public_acl_in_code():
    files = [REPO / "scripts" / "aws_setup.py", REPO / "scripts" / "aws_check.py",
             *sorted((REPO / "backend" / "app" / "cloud").glob("*.py"))]
    pattern = re.compile(r"public-read|authenticated-read|AllUsers|AuthenticatedUsers|put_bucket_acl|put_object_acl|"
                         r"put_bucket_policy|put_bucket_website|\bACL\s*=|GrantRead", re.I)
    hits = [p.name for p in files if pattern.search(p.read_text(encoding="utf-8"))]
    assert not hits, f"不能有公開 ACL 或公開設定：{hits}"


# ---------------------------------------------------------------- T-HN-036
FAKE = {"AWS_ACCESS_KEY_ID": "TESTKEYIDVALUE000000", "AWS_SECRET_ACCESS_KEY": "fake-secret-value-never-print-0001",
        "AWS_SESSION_TOKEN": "fake-session-token-never-print-0002"}


def test_T_HN_036_check_never_prints_credentials(clean_env, monkeypatch):
    for k, v in FAKE.items():
        monkeypatch.setenv(k, v)
    check = _load("aws_check")
    check.load_env_file = lambda: list(FAKE)
    clients = StubbedClients()
    clients.stub("sts").add_response("get_caller_identity", {"Account": "123456789012", "UserId": "u", "Arn": "arn:aws:iam::123456789012:user/x"})
    clients.stub("bedrock").add_client_error("list_foundation_models", service_error_code="AccessDeniedException", http_status_code=403)
    clients.stub("transcribe").add_response("list_transcription_jobs", {"TranscriptionJobSummaries": []})
    clients.stub("comprehend").add_client_error("detect_sentiment", service_error_code="ExpiredTokenException", http_status_code=400)
    out: list[str] = []
    assert check.main([], client_factory=clients, out=out.append) == 0
    clients.assert_done()
    text = "\n".join(out)
    for value in FAKE.values():
        assert value not in text
    rows = {line.split("｜")[0].strip(): line.split("｜")[1] for line in out if "｜" in line}
    assert rows["AWS 憑證"] == "可用" and rows["Transcribe"] == "可用"
    assert rows["Bedrock（模型清單）"] == "被擋"
    assert rows["S3"] == "未設定" and rows["Guardrails"] == "未設定"
    assert rows["Comprehend"] == "憑證過期"


def test_T_HN_036_expired_credentials_stop_early(clean_env, monkeypatch):
    for k, v in FAKE.items():
        monkeypatch.setenv(k, v)
    check = _load("aws_check")
    check.load_env_file = lambda: []
    clients = StubbedClients()
    clients.stub("sts").add_client_error("get_caller_identity", service_error_code="ExpiredToken", http_status_code=403)
    out: list[str] = []
    assert check.main([], client_factory=clients, out=out.append) == 1
    text = "\n".join(out)
    assert text.count("憑證過期") >= 6 and all(v not in text for v in FAKE.values())
