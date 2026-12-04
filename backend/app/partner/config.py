"""客戶端設定。資料在 data/partner/（環境變數 PARTNER_DATA_DIR 可改）；模型設定沿用本 repo 的 LLM 閘道（app.config）。

注意：不能讀 DATA_DIR／RUNTIME_DIR，那是主程式的設定（會指到 data/seed）。
"""
from __future__ import annotations

import os
from pathlib import Path

from ..config import REPO_ROOT

DEMO_DATE = "2026-12-04"  # demo 的「今天」，固定住才不會因實際日期改變 401 應備期別


def env(name: str, default: str = "") -> str:
    value = os.getenv(name, "")
    return value.strip() or default


DATA_DIR = Path(env("PARTNER_DATA_DIR", str(REPO_ROOT / "data" / "partner")))
RUNTIME_DIR = Path(env("PARTNER_RUNTIME_DIR", str(DATA_DIR / "runtime")))
SOURCES_DIR = DATA_DIR / "demo" / "sources"
