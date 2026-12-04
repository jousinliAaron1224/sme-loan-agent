"""AWS Bedrock provider（比賽預設）：boto3 bedrock-runtime 的 Converse API。

憑證走 boto3 的標準來源（AWS_ACCESS_KEY_ID / AWS_SECRET_ACCESS_KEY / AWS_SESSION_TOKEN 環境變數）。
Workshop 的臨時憑證會過期，過期時畫面會顯示錯誤，要回 Workshop Studio 重新拿。
"""
from __future__ import annotations

import json
from typing import Any

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError, NoCredentialsError

from ..types import LLMError, LLMResponse, Message, ToolCall, ToolSpec


def _to_converse_messages(messages: list[Message]) -> list[dict[str, Any]]:
    """Anthropic 格式 → Converse 格式。thinking 等 Bedrock 不認得的 block 直接丟掉。"""
    out = []
    for msg in messages:
        blocks = msg["content"]
        if isinstance(blocks, str):
            blocks = [{"type": "text", "text": blocks}]
        converted = []
        for b in blocks:
            kind = b.get("type")
            if kind == "text" and b.get("text"):
                converted.append({"text": b["text"]})
            elif kind == "tool_use":
                converted.append({"toolUse": {"toolUseId": b["id"], "name": b["name"], "input": b.get("input") or {}}})
            elif kind == "tool_result":
                content = b.get("content", "")
                if not isinstance(content, str):
                    content = json.dumps(content, ensure_ascii=False)
                result = {"toolUseId": b["tool_use_id"], "content": [{"text": content}]}
                if b.get("is_error"):
                    result["status"] = "error"
                converted.append({"toolResult": result})
        if converted:
            out.append({"role": msg["role"], "content": converted})
    return out


class BedrockProvider:
    name = "bedrock"

    def __init__(self, model_id: str, region: str):
        if not model_id:
            raise LLMError("LLM_PROVIDER=bedrock 但沒設定 BEDROCK_MODEL_ID")
        self.model = model_id
        self.client = boto3.client("bedrock-runtime", region_name=region,
                                   config=Config(read_timeout=60, connect_timeout=5, retries={"max_attempts": 2}))

    def complete(self, system: str, messages: list[Message], tools: list[ToolSpec]) -> LLMResponse:
        kwargs: dict[str, Any] = {
            "modelId": self.model,
            "system": [{"text": system}],
            "messages": _to_converse_messages(messages),
            "inferenceConfig": {"maxTokens": 4096},
        }
        if tools:
            kwargs["toolConfig"] = {
                "tools": [
                    {"toolSpec": {"name": t.name, "description": t.description, "inputSchema": {"json": t.input_schema}}}
                    for t in tools
                ]
            }
        try:
            response = self.client.converse(**kwargs)
        except NoCredentialsError as exc:
            raise LLMError("找不到 AWS 憑證（AWS_ACCESS_KEY_ID 等）") from exc
        except ClientError as exc:
            code = exc.response.get("Error", {}).get("Code", "")
            msg = exc.response.get("Error", {}).get("Message", "")
            if code in ("ExpiredTokenException", "UnrecognizedClientException"):
                raise LLMError("AWS 臨時憑證過期或無效，請回 Workshop Studio 重新拿") from exc
            raise LLMError(f"Bedrock 錯誤 {code}：{msg}") from exc
        except BotoCoreError as exc:
            raise LLMError(f"Bedrock 連線錯誤：{exc}") from exc

        blocks = response.get("output", {}).get("message", {}).get("content", [])
        content: list[dict[str, Any]] = []
        text_parts, calls = [], []
        for b in blocks:
            if "text" in b:
                text_parts.append(b["text"])
                content.append({"type": "text", "text": b["text"]})
            elif "toolUse" in b:
                tu = b["toolUse"]
                calls.append(ToolCall(id=tu["toolUseId"], name=tu["name"], input=dict(tu.get("input") or {})))
                content.append({"type": "tool_use", "id": tu["toolUseId"], "name": tu["name"], "input": tu.get("input") or {}})

        stop = response.get("stopReason", "end_turn")
        return LLMResponse(
            content=content,
            text="\n".join(text_parts).strip(),
            tool_calls=calls,
            stop_reason="tool_use" if stop == "tool_use" else stop,
            provider=self.name,
            model=self.model,
        )
