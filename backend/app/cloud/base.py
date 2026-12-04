"""AWS 服務閘道的共用錯誤型別與錯誤分類（鐵律 12）。

錯誤訊息會顯示在步驟面板與狀態列，所以**不能含憑證值**；只放服務名稱、錯誤代碼與原因。
這個檔案不 import boto3／botocore：用例外的類別名稱與 response 判斷，mock 模式不用載入 SDK。
"""
from __future__ import annotations

from typing import Any

FALLBACK_LABEL = "示範結果（AWS 呼叫失敗）"


class CloudError(RuntimeError):
    """AWS 服務呼叫失敗。`state` 給狀態列用：error／expired／denied／not_configured。"""
    state = "error"
    label = "呼叫失敗"

    def __init__(self, message: str, service: str = "", code: str = ""):
        super().__init__(message)
        self.service = service
        self.code = code

    def public(self) -> dict[str, str]:
        return {"service": self.service, "state": self.state, "code": self.code, "message": str(self)}


class CredentialsExpired(CloudError):
    """臨時憑證過期或無效（Workshop 憑證幾小時就會過期）。"""
    state = "expired"
    label = "憑證過期"


class AccessDenied(CloudError):
    """主辦單位沒開放這個服務或動作（AccessDenied）。"""
    state = "denied"
    label = "被擋"


class NotConfigured(CloudError):
    """缺設定：沒有憑證、沒填 S3_BUCKET 或 BEDROCK_GUARDRAIL_ID 等。"""
    state = "not_configured"
    label = "未設定"


EXPIRED_CODES = {"ExpiredToken", "ExpiredTokenException", "RequestExpired", "InvalidClientTokenId",
                 "UnrecognizedClientException", "InvalidToken", "TokenRefreshRequired"}
DENIED_CODES = {"AccessDenied", "AccessDeniedException", "UnauthorizedOperation", "AuthorizationError",
                "AuthorizationErrorException", "NotAuthorized", "UnauthorizedException"}
NOT_FOUND_CODES = {"NoSuchBucket", "ResourceNotFoundException"}
NO_CREDENTIAL_ERRORS = {"NoCredentialsError", "PartialCredentialsError", "NoRegionError"}
CONNECTION_ERRORS = {"EndpointConnectionError", "ConnectTimeoutError", "ReadTimeoutError", "ConnectionClosedError"}


def _code_of(exc: BaseException) -> str:
    response: Any = getattr(exc, "response", None)
    if isinstance(response, dict):
        return str((response.get("Error") or {}).get("Code") or "")
    return ""


def classify(exc: BaseException, service: str) -> CloudError:
    """把 boto3／botocore 的例外換成我們的錯誤型別（訊息不含憑證值）。"""
    if isinstance(exc, CloudError):
        if not exc.service:
            exc.service = service
        return exc
    name = type(exc).__name__
    code = _code_of(exc)
    if code in EXPIRED_CODES:
        return CredentialsExpired(f"{service}：AWS 憑證過期或無效（{code}），請重新貼上 Workshop 憑證", service, code)
    if code in DENIED_CODES:
        return AccessDenied(f"{service}：這個帳號沒有權限（{code}），可用 CLOUD_DISABLE 改用示範模式", service, code)
    if code in NOT_FOUND_CODES:
        return NotConfigured(f"{service}：找不到設定的資源（{code}），請重跑 scripts/aws_setup.py", service, code)
    if name in NO_CREDENTIAL_ERRORS:
        return NotConfigured(f"{service}：沒有 AWS 憑證或區域設定（{name}）", service, name)
    if name in CONNECTION_ERRORS or isinstance(exc, (ConnectionError, TimeoutError)):
        return CloudError(f"{service}：連不上 AWS（{name}）", service, name)
    if code:
        message = ((getattr(exc, "response", {}) or {}).get("Error") or {}).get("Message") or ""
        return CloudError(f"{service}：AWS 回傳錯誤 {code}：{str(message)[:200]}", service, code)
    return CloudError(f"{service}：{name}: {str(exc)[:200]}", service, name)
