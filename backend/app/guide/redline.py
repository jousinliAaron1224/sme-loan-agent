"""F-270 紅線：小幫手的回覆在送給客戶之前用程式檢查禁用語，踩到就整則換成固定的安全回覆。

禁用語主清單只有一份：data/wealth/policy.json 的 banned_phrases（流程 C 也讀這份）。這裡直接讀檔，
不 import wealth／compliance 模組（T-HN-150：官網小幫手不碰後台模組）；再加上小幫手自己的核貸類說法。
"""
from __future__ import annotations

import json
import os
from functools import lru_cache
from pathlib import Path

from ..config import REPO_ROOT

GUIDE_EXTRA = ("保證核准", "一定核准", "保證核貸", "一定貸得到", "保證貸到", "保證過件", "包過", "保證報酬",
               "保證收益", "不會虧")
SAFE_REPLY = ("這個我沒辦法給您保證或具體的商品建議，實際結果要看銀行審核和您的個人狀況。"
              "您可以先看看相關的服務，或留言給行員，請專人跟您說明。")


def _policy_path() -> Path:
    value = os.getenv("WEALTH_DIR", "")
    return (Path(value) if value.strip() else REPO_ROOT / "data" / "wealth") / "policy.json"


@lru_cache(maxsize=1)
def banned_phrases() -> tuple[str, ...]:
    try:
        master = json.loads(_policy_path().read_text(encoding="utf-8")).get("banned_phrases") or []
    except (OSError, ValueError):
        master = []
    return tuple(dict.fromkeys([str(x) for x in master] + list(GUIDE_EXTRA)))


def hits(text: str) -> list[str]:
    return [p for p in banned_phrases() if p and p in (text or "")]


def safe(text: str) -> tuple[str, list[str]]:
    """回傳（可以給客戶看的文字, 命中的禁用語）。命中就整則換成 SAFE_REPLY。"""
    found = hits(text)
    return (SAFE_REPLY, found) if found else (text, [])
