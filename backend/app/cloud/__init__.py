"""AWS 服務閘道（F-30，鐵律 12）：所有非模型類的 AWS 呼叫只能經過這個資料夾。

- 模型呼叫（含看圖）仍然只經過 LLM 閘道（鐵律 1）；這裡不能呼叫 bedrock-runtime 的模型 API（T-HN-030）。
- `get_cloud()` 依 CLOUD_MODE／CLOUD_DISABLE 給每個服務 aws 或 mock adapter：
    cloud.storage（S3）、cloud.transcribe、cloud.guardrails、cloud.sentiment（Comprehend，P1）
- mock 從 `data/demo/fixtures/` 讀固定結果、完全離線，不 import boto3（鐵律 2）。
- aws 失敗：狀態列該服務變紅（cloud.status），有這個檔案的 fixture 就回 fixture 並標
  「示範結果（AWS 呼叫失敗）」與錯誤原因；沒有就丟 CloudError 給 Agent。不能默默換成假結果。
- boto3 只在真的要建 client 時才 import（`Cloud.client()`）。測試可用 `client_factory` 注入 Stubber 的 client。
"""
from __future__ import annotations

import threading
import time
from datetime import datetime, timezone
from typing import Any, Callable

from .base import FALLBACK_LABEL, AccessDenied, CloudError, CredentialsExpired, NotConfigured, classify
from .config import SERVICES, CloudSettings, load_cloud_settings

__all__ = ["Cloud", "CloudError", "CredentialsExpired", "AccessDenied", "NotConfigured", "FALLBACK_LABEL",
           "get_cloud", "current_cloud", "set_cloud", "reset_cloud", "classify", "CloudSettings", "SERVICES"]

LIGHTS = {"ok": "green", "mock": "gray", "unchecked": "gray"}  # 其他狀態（error／expired／denied／not_configured）都是紅燈
STATE_LABELS = {"ok": "可用", "mock": "示範模式", "unchecked": "尚未檢查", "error": "錯誤",
                "expired": "憑證過期", "denied": "被擋", "not_configured": "未設定"}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class StatusBoard:
    """每個服務一個燈（F-35）：綠＝AWS 即時、灰＝示範模式、紅＝錯誤。"""

    def __init__(self, settings: CloudSettings):
        self._settings = settings
        self._lock = threading.Lock()
        self._items: dict[str, dict[str, Any]] = {}
        self.checked_at: str | None = None
        for key in SERVICES:
            self._set(key, "mock" if settings.service_mode(key) == "mock" else "unchecked", "")

    def _set(self, key: str, state: str, message: str) -> None:
        mode = self._settings.service_mode(key)
        if mode == "mock":
            reason = ("CLOUD_MODE=mock" if self._settings.mode != "aws" else "CLOUD_DISABLE 指定用示範模式")
            state, message = "mock", message or reason
        with self._lock:
            self._items[key] = {"service": key, "label": SERVICES[key], "mode": mode, "state": state,
                                "state_label": STATE_LABELS.get(state, state), "light": LIGHTS.get(state, "red"),
                                "message": message, "updated_at": _now()}

    def mark_ok(self, key: str, message: str = "") -> None:
        self._set(key, "ok", message)

    def mark_error(self, key: str, err: CloudError) -> None:
        self._set(key, err.state, str(err))

    def get(self, key: str) -> dict[str, Any]:
        with self._lock:
            return dict(self._items[key])

    def snapshot(self) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(self._items[k]) for k in SERVICES]


class Cloud:
    def __init__(self, settings: CloudSettings | None = None,
                 client_factory: Callable[[str], Any] | None = None,
                 sleep: Callable[[float], None] = time.sleep):
        from .guardrails import GuardrailsService
        from .sentiment import SentimentService
        from .storage import build_storage
        from .transcribe import TranscribeService

        self.settings = settings or load_cloud_settings()
        self._client_factory = client_factory
        self._clients: dict[str, Any] = {}
        self.sleep = sleep
        self.status = StatusBoard(self.settings)
        self.storage = build_storage(self)
        self.transcribe = TranscribeService(self)
        self.guardrails = GuardrailsService(self)
        self.sentiment = SentimentService(self)

    def mode(self, service: str) -> str:
        return self.settings.service_mode(service)

    def client(self, name: str) -> Any:
        """建 AWS client（只在 aws 模式會被呼叫）。boto3 延遲 import，mock 模式不載入。"""
        if name not in self._clients:
            if self._client_factory is not None:
                self._clients[name] = self._client_factory(name)
            else:
                import boto3  # noqa: PLC0415  只有 aws 模式走到這裡
                self._clients[name] = boto3.client(name, region_name=self.settings.region)
        return self._clients[name]

    def fail(self, key: str, exc: BaseException) -> CloudError:
        """把例外分類、記到狀態列，回傳 CloudError（呼叫端決定要回 fixture 還是丟出去）。"""
        err = classify(exc, SERVICES.get(key, key))
        target = next((k for k, label in SERVICES.items() if label == err.service), key)
        self.status.mark_error(target, err)
        return err

    def status_report(self, refresh: bool = False) -> dict[str, Any]:
        """GET /api/cloud/status：aws 模式第一次查詢時檢查一次（啟動不連線，避免拖慢或讓離線測試連網）。"""
        never_checked = self.status.checked_at is None and self.settings.mode == "aws" and all(
            s["state"] in ("unchecked", "mock") for s in self.status.snapshot())
        if refresh or never_checked:  # 已經有真實呼叫的結果（例如憑證過期）就不要自動蓋掉
            self.refresh_status()
        return {"mode": self.settings.mode, "region": self.settings.region if self.settings.mode == "aws" else "",
                "disabled": sorted(self.settings.disabled), "checked_at": self.status.checked_at,
                "services": self.status.snapshot()}

    def refresh_status(self) -> None:
        from .checks import check_service

        for key in SERVICES:
            if self.mode(key) == "mock":
                self.status._set(key, "mock", "")
                continue
            result = check_service(key, self)
            self.status._set(key, result["state"], result["message"])
        self.status.checked_at = _now()


_cloud: Cloud | None = None
_cloud_lock = threading.Lock()


def get_cloud() -> Cloud:
    global _cloud
    with _cloud_lock:
        if _cloud is None:
            _cloud = Cloud()
        return _cloud


def current_cloud() -> Cloud | None:
    """已經建立的 Cloud（還沒建立就回 None，不會因此建立）。"""
    return _cloud


def set_cloud(cloud: Cloud | None) -> None:
    """測試用：換成注入假 client 的 Cloud；傳 None 等於 reset。"""
    global _cloud
    with _cloud_lock:
        _cloud = cloud


def reset_cloud() -> None:
    """改了環境變數後重新建立（下次 get_cloud() 重讀設定）。"""
    set_cloud(None)
