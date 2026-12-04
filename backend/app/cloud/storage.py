"""S3 暫存（F-32 用）：Transcribe 要從 S3 讀音檔、把結果寫回 S3，用完就刪。

bucket 由 scripts/aws_setup.py 建立：封鎖公開存取四項全開、預設加密、生命週期 1 天自動刪除（鐵律 6）。
這裡只有上傳、讀 JSON、刪除三個動作；**不設定任何 ACL**（bucket 是 BucketOwnerEnforced）。
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import TYPE_CHECKING, Any

from .base import NotConfigured, classify

if TYPE_CHECKING:
    from . import Cloud

SERVICE = "S3"


class MockStorage:
    """離線替身：物件只放在記憶體，不連網。"""
    mode = "mock"
    bucket = "mock-bucket"

    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}

    def upload(self, local_path: Path, key: str) -> dict[str, str]:
        self.objects[key] = Path(local_path).read_bytes()
        return {"bucket": self.bucket, "key": key}

    def read_json(self, key: str) -> Any:
        return json.loads(self.objects[key].decode("utf-8"))

    def delete(self, key: str) -> None:
        self.objects.pop(key, None)


class AwsStorage:
    mode = "aws"

    def __init__(self, cloud: "Cloud"):
        self._cloud = cloud
        self.bucket = cloud.settings.s3_bucket

    def _client(self) -> Any:
        if not self.bucket:
            raise NotConfigured("S3：沒有設定 S3_BUCKET，請先跑 scripts/aws_setup.py", SERVICE)
        return self._cloud.client("s3")

    def upload(self, local_path: Path, key: str) -> dict[str, str]:
        try:
            # 音檔上限 20 MB，直接 put_object（比 upload_file 好測，也不會自動分段）
            self._client().put_object(Bucket=self.bucket, Key=key, Body=Path(local_path).read_bytes())
        except Exception as exc:
            raise classify(exc, SERVICE) from exc
        return {"bucket": self.bucket, "key": key}

    def read_json(self, key: str) -> Any:
        try:
            body = self._client().get_object(Bucket=self.bucket, Key=key)["Body"].read()
        except Exception as exc:
            raise classify(exc, SERVICE) from exc
        return json.loads(body.decode("utf-8"))

    def delete(self, key: str) -> None:
        try:
            self._client().delete_object(Bucket=self.bucket, Key=key)
        except Exception as exc:
            raise classify(exc, SERVICE) from exc


def build_storage(cloud: "Cloud") -> MockStorage | AwsStorage:
    return AwsStorage(cloud) if cloud.mode("s3") == "aws" else MockStorage()
