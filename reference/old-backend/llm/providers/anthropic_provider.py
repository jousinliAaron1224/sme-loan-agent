"""Anthropic API provider（備用：Bedrock 出狀況時用）。金鑰從環境變數 ANTHROPIC_API_KEY 讀。"""
from __future__ import annotations

from typing import Any

import anthropic

from ..types import LLMError, LLMResponse, Message, ToolCall, ToolSpec


class AnthropicProvider:
    name = "anthropic"

    def __init__(self, model: str, effort: str = "low"):
        self.model = model
        self.effort = effort
        self.client = anthropic.Anthropic(max_retries=2, timeout=120)

    def complete(self, system: str, messages: list[Message], tools: list[ToolSpec]) -> LLMResponse:
        try:
            response = self.client.beta.messages.create(
                model=self.model,
                max_tokens=16000,
                system=system,
                messages=messages,
                tools=[{"name": t.name, "description": t.description, "input_schema": t.input_schema} for t in tools],
                # 摘要版思考內容會顯示在步驟面板的「想做什麼」
                thinking={"type": "adaptive", "display": "summarized"},
                output_config={"effort": self.effort},
                # 安全分類器拒答時，由伺服器自動改用備援模型重跑
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
            )
        except anthropic.AuthenticationError as exc:
            raise LLMError("Anthropic 金鑰無效或沒設定（ANTHROPIC_API_KEY）") from exc
        except anthropic.RateLimitError as exc:
            raise LLMError("Anthropic 速率限制，稍後再試") from exc
        except anthropic.APIConnectionError as exc:
            raise LLMError("連不到 Anthropic API（網路問題）") from exc
        except anthropic.APIStatusError as exc:
            raise LLMError(f"Anthropic API 錯誤 {exc.status_code}：{exc.message}") from exc

        content: list[dict[str, Any]] = [block.to_dict() for block in response.content]
        text_parts, thoughts, calls = [], [], []
        for block in response.content:
            if block.type == "text":
                text_parts.append(block.text)
            elif block.type == "thinking" and getattr(block, "thinking", ""):
                thoughts.append(block.thinking)
            elif block.type == "tool_use":
                calls.append(ToolCall(id=block.id, name=block.name, input=dict(block.input or {})))

        text = "\n".join(text_parts).strip()
        if response.stop_reason == "refusal" and not text:
            text = "抱歉，這個問題我沒辦法協助。"
        return LLMResponse(
            content=content,
            text=text,
            thoughts=thoughts,
            tool_calls=calls,
            stop_reason=response.stop_reason or "end_turn",
            provider=self.name,
            model=response.model,
        )
