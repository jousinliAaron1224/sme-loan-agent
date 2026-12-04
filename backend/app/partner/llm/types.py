"""沿用本 repo LLM 閘道的型別（app.llm.types）；保留這個模組讓客戶端原本的 import 不用改。"""
from __future__ import annotations

from ...llm.types import LLMError, LLMResponse, Message, Provider, ToolCall, ToolSpec

__all__ = ["LLMError", "LLMResponse", "Message", "Provider", "ToolCall", "ToolSpec"]
