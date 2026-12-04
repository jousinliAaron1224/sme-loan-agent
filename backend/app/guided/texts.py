"""引導式工作頁的固定文字劇本取用入口（提問、總結句、打字發問的回答）。

文字放在 app/llm/providers/mock_guided.py（純文字，不呼叫模型、不經閘道）。各模組的 guided.py
一律從這裡取用，不要自己 import app.llm：模組的規則與計算程式不依賴模型模組（T-HN-027、T-HN-056），
劇本文字屬於引導層。
"""
from __future__ import annotations

from types import ModuleType


def script() -> ModuleType:
    from ..llm.providers import mock_guided
    return mock_guided


def marketing_script() -> ModuleType:
    """行銷引導頁沿用流程 D 的 mock 劇本（預設客群條件、企劃段落順序、文案改寫規則；純文字與程式，不呼叫模型）。"""
    from ..llm.providers import mock_marketing
    return mock_marketing
