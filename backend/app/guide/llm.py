"""小幫手的模型出口：一律是 LLMGateway（app.llm.gateway，鐵律 1）。

- GUIDE_LLM_PROVIDER 空白 = 跟著 LLM_PROVIDER；設 mock = 官網小幫手固定用劇本（官網公開時的保險）。
- 實際走 mock 時用 LLMGateway(GuideMockProvider)：直接走小幫手劇本，不受主 MockProvider 分派順序影響，斷網也能跑。
- 真模型失敗時由 agent.py 退回 mock_gateway()（demo 穩定優先）。
"""
from __future__ import annotations

from dataclasses import replace
from functools import lru_cache

from ..config import load_settings
from ..llm import gateway as main_gateway
from ..llm.gateway import LLMGateway


@lru_cache(maxsize=1)
def mock_gateway() -> LLMGateway:
    from ..llm.providers.mock_guide import GuideMockProvider
    return LLMGateway(GuideMockProvider())


def get_guide_gateway() -> LLMGateway:
    settings = load_settings()
    name = settings.guide_llm_provider or settings.llm_provider
    if name == "mock":
        return mock_gateway()
    if name == settings.llm_provider:
        return main_gateway.get_gateway()
    return LLMGateway(main_gateway.build_provider(replace(settings, llm_provider=name)))
