"""F-42、F-43：Bedrock provider 穩定性（T-HN-210～213）。全部用假 client，不連 AWS（鐵律 37）。"""
from __future__ import annotations

import logging

import pytest
from botocore.exceptions import ClientError

from app.config import load_settings
from app.llm.providers.bedrock_provider import BedrockProvider
from app.llm.types import LLMError

OK = {"output": {"message": {"role": "assistant", "content": [{"text": "好的"}]}}, "stopReason": "end_turn"}


def _error(code: str) -> ClientError:
    return ClientError({"Error": {"Code": code, "Message": f"{code} 測試"}}, "Converse")


class FakeClient:
    """攔下 converse 參數；errors 依序丟出，丟完就回 OK。"""

    def __init__(self, errors=()):
        self.errors = list(errors)
        self.calls: list[dict] = []

    def converse(self, **kwargs):
        self.calls.append(kwargs)
        if self.errors:
            raise self.errors.pop(0)
        return OK


def _provider(client, max_tokens=None, waits=None):
    return BedrockProvider(model_id="us.test-model", region="us-east-1", client=client,
                           max_tokens=max_tokens, sleep=(waits.append if waits is not None else lambda s: None))


def test_T_HN_210_merge_same_role_messages():
    client = FakeClient()
    messages = [
        {"role": "user", "content": "查一下帳戶"},
        {"role": "assistant", "content": [{"type": "tool_use", "id": "t1", "name": "get_time", "input": {}}]},
        {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t1", "content": "14:50"}]},
        {"role": "user", "content": "順便補充：要台幣"},
        {"role": "assistant", "content": "好"},
        {"role": "assistant", "content": [{"type": "thinking", "thinking": "x"}, {"type": "text", "text": "再說一次"}]},
    ]
    result = _provider(client, max_tokens=4096).complete("你是助理", messages, [])
    assert result.text == "好的"
    sent = client.calls[0]["messages"]
    roles = [m["role"] for m in sent]
    assert roles == ["user", "assistant", "user", "assistant"]
    assert all(a != b for a, b in zip(roles, roles[1:]))
    merged = sent[2]["content"]
    assert merged[0]["toolResult"]["toolUseId"] == "t1"
    assert merged[1] == {"text": "順便補充：要台幣"}
    assert sent[3]["content"] == [{"text": "好"}, {"text": "再說一次"}]


def test_T_HN_211_no_empty_text_or_system():
    client = FakeClient()
    messages = [{"role": "user", "content": [{"type": "text", "text": ""}, {"type": "text", "text": "  "},
                                              {"type": "text", "text": "你好"}]},
                {"role": "assistant", "content": ""}]
    _provider(client, max_tokens=4096).complete("", messages, [])
    sent = client.calls[0]
    assert "system" not in sent
    texts = [b["text"] for m in sent["messages"] for b in m["content"] if "text" in b]
    assert texts == ["你好"]
    assert [m["role"] for m in sent["messages"]] == ["user"]
    # system 只有空白也不送
    _provider(client, max_tokens=4096).complete("   ", [{"role": "user", "content": "hi"}], [])
    assert "system" not in client.calls[1]
    # 有內容時照送
    _provider(client, max_tokens=4096).complete("規則", [{"role": "user", "content": "hi"}], [])
    assert client.calls[2]["system"] == [{"text": "規則"}]


def test_T_HN_212_retry_only_transient_errors():
    msgs = [{"role": "user", "content": "hi"}]
    # 前兩次 throttling、第三次成功（等待換成記錄，不真的睡）
    waits: list = []
    client = FakeClient([_error("ThrottlingException"), _error("ThrottlingException")])
    assert _provider(client, 4096, waits).complete("s", msgs, []).text == "好的"
    assert len(client.calls) == 3
    assert waits == [1, 3]
    # 另外兩種暫時性錯誤也重試
    client = FakeClient([_error("ServiceUnavailableException"), _error("ModelNotReadyException")])
    assert _provider(client, 4096).complete("s", msgs, []).text == "好的"
    assert len(client.calls) == 3
    # AccessDenied 不重試
    client = FakeClient([_error("AccessDeniedException")])
    with pytest.raises(LLMError, match="Bedrock 錯誤 AccessDeniedException"):
        _provider(client, 4096).complete("s", msgs, [])
    assert len(client.calls) == 1
    # 連續 3 次 throttling → LLMError，共 3 次
    client = FakeClient([_error("ThrottlingException")] * 3)
    with pytest.raises(LLMError, match="ThrottlingException"):
        _provider(client, 4096).complete("s", msgs, [])
    assert len(client.calls) == 3
    # 憑證過期維持原本的訊息、不重試
    client = FakeClient([_error("ExpiredTokenException")])
    with pytest.raises(LLMError, match="Workshop Studio"):
        _provider(client, 4096).complete("s", msgs, [])
    assert len(client.calls) == 1


def test_T_HN_213_max_tokens_setting(monkeypatch, caplog):
    msgs = [{"role": "user", "content": "hi"}]

    def sent_max_tokens():
        client = FakeClient()
        _provider(client).complete("s", msgs, [])
        return client.calls[0]["inferenceConfig"]["maxTokens"]

    monkeypatch.delenv("BEDROCK_MAX_TOKENS", raising=False)
    assert load_settings().bedrock_max_tokens == 4096
    assert sent_max_tokens() == 4096
    monkeypatch.setenv("BEDROCK_MAX_TOKENS", "1024")
    assert sent_max_tokens() == 1024
    monkeypatch.setenv("BEDROCK_MAX_TOKENS", "abc")
    with caplog.at_level(logging.WARNING, logger="app.config"):
        assert sent_max_tokens() == 4096
    assert "BEDROCK_MAX_TOKENS" in caplog.text
