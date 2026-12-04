"""AWS Bedrock provider（比賽預設）：boto3 bedrock-runtime 的 Converse API。

憑證走 boto3 的標準來源（AWS_ACCESS_KEY_ID / AWS_SECRET_ACCESS_KEY / AWS_SESSION_TOKEN 環境變數）。
Workshop 的臨時憑證會過期，過期時畫面會顯示錯誤，要回 Workshop Studio 重新拿。
"""
from __future__ import annotations

import json
import time
from typing import Any, Callable

import boto3
from botocore.exceptions import BotoCoreError, ClientError, NoCredentialsError

from ..types import EmbeddingUnsupported, LLMError, LLMResponse, Message, ToolCall, ToolSpec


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
            if kind == "text" and (b.get("text") or "").strip():  # F-42：空字串（含只有空白）不送
                converted.append({"text": b["text"]})
            elif kind in ("image", "document") and isinstance(b.get("source"), dict):  # F-31 看圖
                import base64
                src = b["source"]
                raw = base64.b64decode(src.get("data", ""))
                media = src.get("media_type", "")
                if kind == "image":
                    fmt = "jpeg" if media.endswith(("jpeg", "jpg")) else "png"
                    converted.append({"image": {"format": fmt, "source": {"bytes": raw}}})
                else:
                    converted.append({"document": {"format": "pdf", "name": "uploaded-document", "source": {"bytes": raw}}})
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
        if not converted:
            continue
        # F-42：Converse 要求 user／assistant 交替；相鄰同角色的訊息合併成一則（內容順序不變）
        if out and out[-1]["role"] == msg["role"]:
            out[-1]["content"].extend(converted)
        else:
            out.append({"role": msg["role"], "content": converted})
    return out


# F-42：暫時性錯誤最多重試 2 次（等 1、3 秒，工程預設）；其他錯誤不重試
RETRYABLE_CODES = ("ThrottlingException", "ServiceUnavailableException", "ModelNotReadyException")
RETRY_WAITS = (1, 3)


class BedrockProvider:
    name = "bedrock"

    def __init__(self, model_id: str, region: str, embed_model_id: str = "",
                 max_tokens: int | None = None, client: Any = None,
                 sleep: Callable[[float], None] = time.sleep):
        if not model_id:
            raise LLMError("LLM_PROVIDER=bedrock 但沒設定 BEDROCK_MODEL_ID")
        self.model = model_id
        self.embed_model = embed_model_id
        if max_tokens is None:  # F-43：沒指定就讀 BEDROCK_MAX_TOKENS（沒填＝4096）
            from ...config import load_settings
            max_tokens = load_settings().bedrock_max_tokens
        self.max_tokens = max_tokens
        self.sleep = sleep  # 測試換成不等待的函式
        self.client = client if client is not None else boto3.client("bedrock-runtime", region_name=region)

    def embed(self, texts: list[str], kind: str = "document") -> list[list[float]]:
        """F-16：Bedrock embedding（invoke_model）。支援 Cohere Embed（一次最多 96 段）與 Titan Text Embeddings（一次一段）。"""
        if not self.embed_model:
            raise EmbeddingUnsupported("沒設定 BEDROCK_EMBED_MODEL_ID")
        out: list[list[float]] = []
        try:
            if "cohere" in self.embed_model:
                input_type = "search_query" if kind == "query" else "search_document"
                for i in range(0, len(texts), 96):
                    body = {"texts": texts[i:i + 96], "input_type": input_type, "embedding_types": ["float"]}
                    data = self._invoke(body)
                    vectors = data["embeddings"]
                    out.extend(vectors["float"] if isinstance(vectors, dict) else vectors)
            else:
                for text in texts:
                    out.append(self._invoke({"inputText": text})["embedding"])
        except NoCredentialsError as exc:
            raise LLMError("找不到 AWS 憑證（AWS_ACCESS_KEY_ID 等）") from exc
        except ClientError as exc:
            code = exc.response.get("Error", {}).get("Code", "")
            raise LLMError(f"Bedrock embedding 錯誤 {code}：{exc.response.get('Error', {}).get('Message', '')}") from exc
        except BotoCoreError as exc:
            raise LLMError(f"Bedrock 連線錯誤：{exc}") from exc
        return out

    def _invoke(self, body: dict) -> dict:
        response = self.client.invoke_model(modelId=self.embed_model, body=json.dumps(body),
                                            contentType="application/json", accept="application/json")
        return json.loads(response["body"].read())

    def complete(self, system: str, messages: list[Message], tools: list[ToolSpec]) -> LLMResponse:
        kwargs: dict[str, Any] = {
            "modelId": self.model,
            "messages": _to_converse_messages(messages),
            "inferenceConfig": {"maxTokens": self.max_tokens},
        }
        if system and system.strip():  # F-42：system 空時不送
            kwargs["system"] = [{"text": system}]
        if tools:
            kwargs["toolConfig"] = {
                "tools": [
                    {"toolSpec": {"name": t.name, "description": t.description, "inputSchema": {"json": t.input_schema}}}
                    for t in tools
                ]
            }
        try:
            response = self._converse_with_retry(kwargs)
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

        return self._parse(response)

    def _converse_with_retry(self, kwargs: dict[str, Any]) -> dict:
        """F-42：只對 RETRYABLE_CODES 重試，最多 len(RETRY_WAITS) 次；最後一次的錯誤原樣往外丟。"""
        for attempt in range(len(RETRY_WAITS) + 1):
            try:
                return self.client.converse(**kwargs)
            except ClientError as exc:
                code = exc.response.get("Error", {}).get("Code", "")
                if code not in RETRYABLE_CODES or attempt >= len(RETRY_WAITS):
                    raise
                self.sleep(RETRY_WAITS[attempt])
        raise AssertionError("unreachable")

    def _parse(self, response: dict) -> LLMResponse:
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
