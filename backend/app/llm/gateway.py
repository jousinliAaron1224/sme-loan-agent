"""LLM 閘道：全專案唯一呼叫模型的出口。LLM_PROVIDER 沒填＝mock。模型連不上時自動改用 mock，demo 不中斷。"""
from __future__ import annotations

import logging
from functools import lru_cache

from ..config import load_settings
from .providers.mock_provider import MockProvider
from .types import LLMError, LLMResponse, Message, Provider, ToolSpec

log = logging.getLogger("llm")


def build_provider() -> Provider:
    s = load_settings()
    if s.llm_provider == "mock":
        return MockProvider()
    if s.llm_provider == "anthropic":
        from .providers.anthropic_provider import AnthropicProvider
        return AnthropicProvider(model=s.anthropic_model)
    if s.llm_provider == "bedrock":
        from .providers.bedrock_provider import BedrockProvider
        return BedrockProvider(model_id=s.bedrock_model_id, region=s.aws_region)
    raise LLMError(f"LLM_PROVIDER={s.llm_provider!r} 不支援，請用 mock／anthropic／bedrock")


class Gateway:
    def __init__(self, provider: Provider, startup_error: str = ""):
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


@lru_cache(maxsize=1)
def get_gateway() -> Gateway:
    try:
        return Gateway(build_provider())
    except Exception as exc:  # 設定錯誤也要能 demo
        log.warning("模型設定有誤，改用 mock：%s", exc)
        return Gateway(MockProvider(), str(exc))


@lru_cache(maxsize=1)
def mock_gateway() -> Gateway:
    return Gateway(MockProvider())
