"""客戶端的模型出口：轉接本 repo 的 LLM 閘道（app.llm.gateway.get_gateway()，架構鐵律 1）。

- 主閘道是 mock（LLM_PROVIDER 沒填）時，直接用客戶端的關鍵字劇本（app.llm.providers.mock_partner），
  不受主閘道 mock 分派順序影響，離線 demo 一定能跑完。
- 主閘道是 bedrock／anthropic 時照用；呼叫失敗丟 LLMError，由 agent/loop.py 退回 mock_gateway()（一輪內不混用兩個模型）。
- 主閘道設定有誤（例如 LLM_PROVIDER 打錯）也改用 mock，錯誤顯示在 /api/partner/health。
"""
from __future__ import annotations

import logging

from ...llm import gateway as main_gateway
from ...llm.providers.mock_partner import PartnerMockProvider
from .types import LLMError, LLMResponse, Message, ToolSpec

log = logging.getLogger("llm.partner")


class _Main:
    """把主閘道包成 provider 介面（name／model／complete）。"""

    def __init__(self, gw):
        self.gw = gw
        self.name = gw.provider_name
        self.model = gw.model

    def complete(self, system: str, messages: list[Message], tools: list[ToolSpec]) -> LLMResponse:
        return self.gw.complete(system, messages, tools)


class Gateway:
    def __init__(self, provider, startup_error: str = ""):
        self.provider = provider
        self.last_error = startup_error

    @property
    def is_mock(self) -> bool:
        return self.provider.name == "mock"

    def complete(self, system: str, messages: list[Message], tools: list[ToolSpec]) -> LLMResponse:
        """失敗時丟 LLMError；要不要退回 mock 由呼叫端決定（agent 一輪內不能混用兩個模型）。"""
        try:
            r = self.provider.complete(system, messages, tools)
            self.last_error = ""
            return r
        except Exception as exc:
            self.last_error = str(exc) if isinstance(exc, LLMError) else f"{type(exc).__name__}: {exc}"
            log.warning("模型呼叫失敗：%s", self.last_error)
            raise exc if isinstance(exc, LLMError) else LLMError(self.last_error) from exc


_cache: dict[str, object] = {}


def get_gateway() -> Gateway:
    """跟著主閘道走（主閘道 reset_gateway() 後這裡也會換）。"""
    try:
        inner = main_gateway.get_gateway()
    except Exception as exc:  # 設定錯誤也要能 demo
        if _cache.get("inner") != "error":
            log.warning("模型設定有誤，改用 mock：%s", exc)
            _cache.update(inner="error", gw=Gateway(PartnerMockProvider(), str(exc)))
        return _cache["gw"]
    if _cache.get("inner") is not inner:
        provider = PartnerMockProvider() if inner.provider_name == "mock" else _Main(inner)
        _cache.update(inner=inner, gw=Gateway(provider))
    return _cache["gw"]


def mock_gateway() -> Gateway:
    if "mock" not in _cache:
        _cache["mock"] = Gateway(PartnerMockProvider())
    return _cache["mock"]
