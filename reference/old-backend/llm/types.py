"""LLM 閘道的共用型別。

對話格式統一用 Anthropic Messages 的 content blocks（dict）：
  {"role": "user"|"assistant", "content": [block, ...]}
  block 種類：text / tool_use / tool_result / thinking（只有 anthropic provider 會產生）
各 provider 自己負責轉成供應商的格式。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol

Message = dict[str, Any]


@dataclass
class ToolSpec:
    """給模型看的工具定義（不含執行邏輯）。"""
    name: str
    description: str
    input_schema: dict[str, Any]


@dataclass
class ToolCall:
    id: str
    name: str
    input: dict[str, Any]


@dataclass
class LLMResponse:
    # 要原樣存回對話歷史的 assistant content blocks
    content: list[dict[str, Any]]
    # 方便 Agent 迴圈使用的整理結果
    text: str
    thoughts: list[str] = field(default_factory=list)
    tool_calls: list[ToolCall] = field(default_factory=list)
    stop_reason: str = "end_turn"
    provider: str = ""
    model: str = ""


class LLMError(RuntimeError):
    """模型呼叫失敗（金鑰錯、憑證過期、網路斷）。訊息會顯示在畫面上，不能含金鑰。"""


class EmbeddingUnsupported(LLMError):
    """目前的 provider 沒有 embedding（anthropic、mock，或 bedrock 沒設 BEDROCK_EMBED_MODEL_ID）。
    知識庫收到這個錯誤就只用 BM25＋代碼兩路召回（F-16）。"""


class Provider(Protocol):
    name: str
    model: str

    def complete(self, system: str, messages: list[Message], tools: list[ToolSpec]) -> LLMResponse: ...
