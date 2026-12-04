"""從環境變數讀設定。所有環境變數的名稱與用途見 ARCHITECTURE.md 第 5 節。"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]


def _env(name: str, default: str = "") -> str:
    # .env 裡寫了欄位但沒填值時，docker compose 會給空字串；空字串一律當作沒設定
    value = os.getenv(name, "")
    return value if value.strip() else default


@dataclass(frozen=True)
class Settings:
    llm_provider: str
    anthropic_model: str
    anthropic_effort: str
    bedrock_model_id: str
    bedrock_embed_model_id: str
    aws_region: str
    data_dir: Path
    kb_dir: Path
    kb_cache_dir: Path
    static_dir: Path          # 停用（F-226 起改用 staff_static_dir；保留欄位，值與 staff_static_dir 相同）
    staff_static_dir: Path    # 後台（frontend/）build 位置，掛在 /staff（F-226）
    web_static_dir: Path      # 官網（web/）build 位置，掛在 /（F-226）


def load_settings() -> Settings:
    # STAFF_STATIC_DIR 沒填時沿用舊的 STATIC_DIR（別名），都沒填 = frontend/dist
    staff = Path(_env("STAFF_STATIC_DIR", _env("STATIC_DIR", str(REPO_ROOT / "frontend" / "dist"))))
    return Settings(
        llm_provider=_env("LLM_PROVIDER", "mock").lower(),
        anthropic_model=_env("ANTHROPIC_MODEL", "claude-opus-5-5"),
        anthropic_effort=_env("ANTHROPIC_EFFORT", "low"),
        bedrock_model_id=_env("BEDROCK_MODEL_ID"),
        bedrock_embed_model_id=_env("BEDROCK_EMBED_MODEL_ID"),
        aws_region=_env("AWS_REGION", _env("AWS_DEFAULT_REGION", "us-east-1")),
        data_dir=Path(_env("DATA_DIR", str(REPO_ROOT / "data" / "seed"))),
        kb_dir=Path(_env("KB_DIR", str(REPO_ROOT / "data" / "kb"))),
        kb_cache_dir=Path(_env("KB_CACHE_DIR", str(REPO_ROOT / "data" / "kb_cache"))),
        static_dir=staff,
        staff_static_dir=staff,
        web_static_dir=Path(_env("WEB_STATIC_DIR", str(REPO_ROOT / "web" / "dist"))),
    )
