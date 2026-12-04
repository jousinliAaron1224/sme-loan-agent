"""從環境變數讀設定。空字串視為沒設定。"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
DEMO_DATE = "2026-12-04"  # demo 的「今天」，固定住才不會因實際日期改變 401 應備期別


def env(name: str, default: str = "") -> str:
    value = os.getenv(name, "")
    return value.strip() or default


@dataclass(frozen=True)
class Settings:
    llm_provider: str
    anthropic_model: str
    bedrock_model_id: str
    aws_region: str


def load_settings() -> Settings:
    return Settings(
        llm_provider=env("LLM_PROVIDER", "mock").lower(),
        anthropic_model=env("ANTHROPIC_MODEL", "claude-opus-5-5"),
        bedrock_model_id=env("BEDROCK_MODEL_ID"),
        aws_region=env("AWS_REGION", env("AWS_DEFAULT_REGION", "us-east-1")),
    )


DATA_DIR = Path(env("DATA_DIR", str(REPO_ROOT / "data")))
RUNTIME_DIR = Path(env("RUNTIME_DIR", str(DATA_DIR / "runtime")))
STATIC_DIR = Path(env("STATIC_DIR", str(REPO_ROOT / "frontend" / "dist")))
