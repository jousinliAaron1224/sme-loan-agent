"""AWS 服務閘道測試的共用工具：botocore Stubber 假 client、aws 模式的 Cloud、暫存資料夾。全部離線。"""
from __future__ import annotations

import io
import json
from pathlib import Path

import botocore.session
from botocore.response import StreamingBody
from botocore.stub import Stubber

from app.cloud import Cloud, CloudSettings

REPO = Path(__file__).resolve().parents[2]
FIXTURES = REPO / "data" / "demo" / "fixtures"


class StubbedClients:
    """依服務名稱建 botocore client（假憑證、不連網）並掛上 Stubber。"""

    def __init__(self) -> None:
        self._session = botocore.session.get_session()
        self.clients: dict = {}
        self.stubbers: dict[str, Stubber] = {}

    def __call__(self, name: str):
        if name not in self.clients:
            fake = {"aws_access_key_id": "testing", "aws_secret_access_key": "testing", "aws_session_token": "testing"}
            client = self._session.create_client(name, region_name="us-east-1", **fake)
            stubber = Stubber(client)
            stubber.activate()
            self.clients[name] = client
            self.stubbers[name] = stubber
        return self.clients[name]

    def stub(self, name: str) -> Stubber:
        self(name)
        return self.stubbers[name]

    def assert_done(self) -> None:
        for stubber in self.stubbers.values():
            stubber.assert_no_pending_responses()


def streaming(data: dict) -> StreamingBody:
    raw = json.dumps(data).encode("utf-8")
    return StreamingBody(io.BytesIO(raw), len(raw))


USAGE = {"topicPolicyUnits": 1, "contentPolicyUnits": 1, "wordPolicyUnits": 0, "sensitiveInformationPolicyUnits": 1,
         "sensitiveInformationPolicyFreeUnits": 0, "contextualGroundingPolicyUnits": 0}


def _settings(mode: str, tmp_path: Path, overrides: dict) -> CloudSettings:
    base = dict(mode=mode, region="us-east-1", fixtures_dir=FIXTURES, cache_dir=tmp_path / "cache",
                wealth_dir=REPO / "data" / "wealth")
    if mode == "aws":
        base.update(s3_bucket="test-bucket", guardrail_id="gr-test", guardrail_version="1")
    base.update(overrides)
    return CloudSettings(**base)


def aws_cloud(tmp_path: Path, clients: StubbedClients, **overrides) -> Cloud:
    return Cloud(settings=_settings("aws", tmp_path, overrides), client_factory=clients, sleep=lambda s: None)


def mock_cloud(tmp_path: Path, **overrides) -> Cloud:
    return Cloud(settings=_settings("mock", tmp_path, overrides))
