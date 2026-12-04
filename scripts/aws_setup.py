"""F-36：在 AWS Workshop 帳號建立 demo 需要的兩種資源（可重複執行）。

1. S3 私有 bucket（Transcribe 暫存用）：名稱 `banking-agent-hackathon-<帳號後 6 碼>-<隨機 4 碼>`，
   封鎖公開存取四項全開、預設加密（SSE-S3）、生命週期 1 天自動刪除、關閉 ACL（BucketOwnerEnforced）。
   已經有同前綴的 bucket（或 .env 的 S3_BUCKET 存在）就沿用，只把上面的設定再套一次。
2. Bedrock Guardrail：依 `backend/app/cloud/guardrail_policy.py` 建立（已存在就更新），再發布一個版本。

最後印出要填進 .env 的 S3_BUCKET、BEDROCK_GUARDRAIL_ID、BEDROCK_GUARDRAIL_VERSION（這些不是秘密）。
憑證從 .env 或環境變數讀，**絕不印出憑證值**。不建立任何公開資源（鐵律 6）。

用法（repo 根目錄）：python scripts/aws_setup.py
"""
from __future__ import annotations

import secrets
import string
import sys
import time
from pathlib import Path
from typing import Any, Callable

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "backend"))

from app.cloud import classify  # noqa: E402
from app.cloud import guardrail_policy as policy  # noqa: E402
from app.cloud.config import load_cloud_settings, load_env_file  # noqa: E402

BUCKET_PREFIX = "banking-agent-hackathon-"
PUBLIC_ACCESS_BLOCK = {"BlockPublicAcls": True, "IgnorePublicAcls": True,
                       "BlockPublicPolicy": True, "RestrictPublicBuckets": True}
ENCRYPTION = {"Rules": [{"ApplyServerSideEncryptionByDefault": {"SSEAlgorithm": "AES256"}}]}
LIFECYCLE = {"Rules": [{"ID": "expire-after-1-day", "Status": "Enabled", "Filter": {"Prefix": ""},
                        "Expiration": {"Days": 1}, "AbortIncompleteMultipartUpload": {"DaysAfterInitiation": 1}}]}


def _random4() -> str:
    return "".join(secrets.choice(string.ascii_lowercase + string.digits) for _ in range(4))


def _error_code(exc: BaseException) -> str:
    response = getattr(exc, "response", None)
    return str(((response or {}).get("Error") or {}).get("Code") or "") if isinstance(response, dict) else ""


def ensure_bucket(s3: Any, account_id: str, region: str, wanted: str = "",
                  random4: Callable[[], str] | None = None) -> tuple[str, bool]:
    """回傳 (bucket 名稱, 是否新建)。先沿用 .env 的 S3_BUCKET，再找同前綴的，都沒有才新建。"""
    if wanted:
        try:
            s3.head_bucket(Bucket=wanted)
            return wanted, False
        except Exception as exc:  # 不存在或沒權限：改找同前綴的
            if _error_code(exc) not in ("404", "NoSuchBucket", "NotFound", "403", "Forbidden"):
                raise
    prefix = f"{BUCKET_PREFIX}{account_id[-6:]}-"
    for b in s3.list_buckets().get("Buckets", []):
        if b.get("Name", "").startswith(prefix):
            return b["Name"], False
    name = prefix + (random4 or _random4)()
    params: dict[str, Any] = {"Bucket": name, "ObjectOwnership": "BucketOwnerEnforced"}
    if region != "us-east-1":
        params["CreateBucketConfiguration"] = {"LocationConstraint": region}
    s3.create_bucket(**params)
    return name, True


def secure_bucket(s3: Any, bucket: str) -> None:
    """每次都重新套用：封鎖公開存取四項 true、預設加密、生命週期 1 天。"""
    s3.put_public_access_block(Bucket=bucket, PublicAccessBlockConfiguration=dict(PUBLIC_ACCESS_BLOCK))
    s3.put_bucket_encryption(Bucket=bucket, ServerSideEncryptionConfiguration=ENCRYPTION)
    s3.put_bucket_lifecycle_configuration(Bucket=bucket, LifecycleConfiguration=LIFECYCLE)


def ensure_guardrail(bedrock: Any, region: str, sleep: Callable[[float], None] = time.sleep,
                     max_wait: int = 60) -> tuple[str, str, bool]:
    """回傳 (guardrail_id, 發布的版本, 是否新建)。已存在同名的就更新設定再發布新版本。"""
    request = policy.guardrail_request(region)
    existing = next((g for g in bedrock.list_guardrails().get("guardrails", [])
                     if g.get("name") == policy.GUARDRAIL_NAME), None)
    if existing:
        guardrail_id = existing["id"]
        bedrock.update_guardrail(guardrailIdentifier=guardrail_id, **request)
        created = False
    else:
        guardrail_id = bedrock.create_guardrail(**request)["guardrailId"]
        created = True
    waited = 0
    while True:  # 建立／更新後要等 READY 才能發布版本
        status = bedrock.get_guardrail(guardrailIdentifier=guardrail_id, guardrailVersion="DRAFT").get("status")
        if status == "READY":
            break
        if status == "FAILED" or waited >= max_wait:
            raise RuntimeError(f"Guardrail 狀態 {status}，請到主控台查看")
        sleep(2)
        waited += 2
    version = bedrock.create_guardrail_version(guardrailIdentifier=guardrail_id,
                                               description="published by scripts/aws_setup.py")["version"]
    return guardrail_id, version, created


def main(argv: list[str] | None = None, client_factory: Callable[[str], Any] | None = None,
         out: Callable[[str], None] = print) -> int:
    loaded = load_env_file()
    if loaded:
        out(f"已從 .env 讀取 {len(loaded)} 個欄位（不顯示值）")
    settings = load_cloud_settings()
    region = settings.region

    if client_factory is None:
        import boto3  # 只有這支腳本與 backend/app/cloud/、LLM 閘道可以 import boto3（T-HN-030）

        def client_factory(name: str) -> Any:
            return boto3.client(name, region_name=region)

    try:
        account = client_factory("sts").get_caller_identity()["Account"]
    except Exception as exc:
        out(f"無法確認 AWS 身分：{classify(exc, 'AWS 憑證')}")
        out("請照 docs/aws-setup.md 第 5 步把 Workshop 憑證貼進 .env 再試。")
        return 1
    out(f"區域：{region}")

    try:
        s3 = client_factory("s3")
        bucket, created = ensure_bucket(s3, account, region, settings.s3_bucket)
        secure_bucket(s3, bucket)
        out(f"S3 bucket：{bucket}（{'新建' if created else '沿用'}；已封鎖公開存取、預設加密、1 天自動刪除）")
    except Exception as exc:
        out(f"S3 設定失敗：{classify(exc, 'S3')}")
        return 1

    try:
        guardrail_id, version, g_created = ensure_guardrail(client_factory("bedrock"), region)
        out(f"Guardrail：{policy.GUARDRAIL_NAME}（{'新建' if g_created else '更新'}，發布版本 {version}）")
    except Exception as exc:
        out(f"Guardrail 設定失敗：{classify(exc, 'Guardrails')}")
        out("Guardrails 不能用時，.env 加 CLOUD_DISABLE=guardrails，合規第二層改用離線規則。")
        guardrail_id, version = "", ""

    out("")
    out("完成。把下面幾行填進 .env（這些不是秘密）：")
    out(f"S3_BUCKET={bucket}")
    out(f"BEDROCK_GUARDRAIL_ID={guardrail_id}")
    out(f"BEDROCK_GUARDRAIL_VERSION={version}")
    out("CLOUD_MODE=aws")
    out("接著跑 python scripts/aws_check.py 檢查每個服務。")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
