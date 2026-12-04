"""LLM 閘道：全專案唯一呼叫模型的出口（架構鐵律 1）。

其他模組只能用 `get_gateway().complete(...)`、`get_gateway().embed(...)`，不能 import anthropic / boto3。
provider 依環境變數 LLM_PROVIDER 選：bedrock / anthropic / mock（沒填時是 mock）。
SDK 在 provider 被選到時才 import，所以 mock 模式不需要裝或連線到任何模型服務。
"""
from __future__ import annotations

from functools import lru_cache

from ..config import Settings, load_settings
from .types import EmbeddingUnsupported, LLMError, LLMResponse, Message, Provider, ToolSpec

SUPPORTED = ("bedrock", "anthropic", "mock")


def build_provider(settings: Settings) -> Provider:
    name = settings.llm_provider
    if name == "mock":
        from .providers.mock_provider import MockProvider
        return MockProvider()
    if name == "anthropic":
        from .providers.anthropic_provider import AnthropicProvider
        return AnthropicProvider(model=settings.anthropic_model, effort=settings.anthropic_effort)
    if name == "bedrock":
        from .providers.bedrock_provider import BedrockProvider
        return BedrockProvider(model_id=settings.bedrock_model_id, region=settings.aws_region,
                               embed_model_id=settings.bedrock_embed_model_id)
    raise LLMError(f"LLM_PROVIDER={name!r} 不支援，請用 {' / '.join(SUPPORTED)}")


class LLMGateway:
    def __init__(self, provider: Provider):
        self.provider = provider

    @property
    def provider_name(self) -> str:
        return self.provider.name

    @property
    def model(self) -> str:
        return self.provider.model

    def complete(self, system: str, messages: list[Message], tools: list[ToolSpec]) -> LLMResponse:
        try:
            return self.provider.complete(system, messages, tools)
        except LLMError:
            raise
        except Exception as exc:  # 供應商 SDK 的各種錯誤統一包成 LLMError，讓畫面顯示
            raise LLMError(f"{self.provider.name} 呼叫失敗：{type(exc).__name__}: {exc}") from exc

    @property
    def embed_model(self) -> str:
        """embedding 模型 ID；沒有就是空字串（知識庫只用兩路召回）。"""
        return getattr(self.provider, "embed_model", "") or ""

    def embed(self, texts: list[str], kind: str = "document") -> list[list[float]]:
        """F-16：文字轉向量。kind 是 document（建索引）或 query（查詢）。不支援時丟 EmbeddingUnsupported。"""
        fn = getattr(self.provider, "embed", None)
        if fn is None or not self.embed_model:
            raise EmbeddingUnsupported(f"{self.provider.name} 沒有 embedding，知識庫只用 BM25＋代碼兩路")
        try:
            return fn(texts, kind)
        except LLMError:
            raise
        except Exception as exc:
            raise LLMError(f"{self.provider.name} embedding 失敗：{type(exc).__name__}: {exc}") from exc


@lru_cache(maxsize=1)
def get_gateway() -> LLMGateway:
    return LLMGateway(build_provider(load_settings()))


def reset_gateway() -> None:
    """測試或改了環境變數後重新建立 provider。"""
    get_gateway.cache_clear()
