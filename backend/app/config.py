"""從環境變數讀設定。所有環境變數的名稱與用途見 ARCHITECTURE.md 第 5 節。"""
from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
log = logging.getLogger(__name__)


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
    # 官網 AI 小幫手（F-262～F-272）；數字是工程預設，可用環境變數調
    bedrock_max_tokens: int = 4096        # F-43：BEDROCK_MAX_TOKENS（沒填或不是正整數 = 4096）
    guide_llm_provider: str = ""          # 空白 = 跟著 LLM_PROVIDER；mock = 官網小幫手固定用劇本
    guide_max_turns: int = 20             # 每段對話最多幾輪（F-271）
    guide_ip_per_hour: int = 60           # 每個 IP 每小時最多幾則訊息（F-271）
    guide_max_chars: int = 500            # 每則訊息最多幾字（F-271）
    guide_max_questions: int = 3          # 釐清最多幾題（F-263）
    guide_idle_minutes: int = 30          # 對話閒置多久清掉（7.4）
    guide_public_dir: Path = REPO_ROOT / "data" / "public"
    guide_handoffs_file: Path = REPO_ROOT / "data" / "runtime" / "guide_handoffs.jsonl"


def _int(name: str, default: int) -> int:
    try:
        return max(1, int(_env(name, str(default))))
    except ValueError:
        return default


def _max_tokens() -> int:
    """F-43：BEDROCK_MAX_TOKENS；沒填 = 4096，不是正整數時記 log 並用 4096。"""
    raw = _env("BEDROCK_MAX_TOKENS")
    if not raw:
        return 4096
    try:
        value = int(raw.strip())
        if value < 1:
            raise ValueError(raw)
        return value
    except ValueError:
        log.warning("BEDROCK_MAX_TOKENS=%r 不是正整數，改用 4096", raw)
        return 4096


def load_settings() -> Settings:
    # STAFF_STATIC_DIR 沒填時沿用舊的 STATIC_DIR（別名），都沒填 = frontend/dist
    staff = Path(_env("STAFF_STATIC_DIR", _env("STATIC_DIR", str(REPO_ROOT / "frontend" / "dist"))))
    return Settings(
        llm_provider=_env("LLM_PROVIDER", "mock").lower(),
        anthropic_model=_env("ANTHROPIC_MODEL", "claude-opus-5-5"),
        anthropic_effort=_env("ANTHROPIC_EFFORT", "low"),
        bedrock_model_id=_env("BEDROCK_MODEL_ID"),
        bedrock_embed_model_id=_env("BEDROCK_EMBED_MODEL_ID"),
        bedrock_max_tokens=_max_tokens(),
        aws_region=_env("AWS_REGION", _env("AWS_DEFAULT_REGION", "us-east-1")),
        data_dir=Path(_env("DATA_DIR", str(REPO_ROOT / "data" / "seed"))),
        kb_dir=Path(_env("KB_DIR", str(REPO_ROOT / "data" / "kb"))),
        kb_cache_dir=Path(_env("KB_CACHE_DIR", str(REPO_ROOT / "data" / "kb_cache"))),
        static_dir=staff,
        staff_static_dir=staff,
        web_static_dir=Path(_env("WEB_STATIC_DIR", str(REPO_ROOT / "web" / "dist"))),
        guide_llm_provider=_env("GUIDE_LLM_PROVIDER").lower(),
        guide_max_turns=_int("GUIDE_MAX_TURNS", 20),
        guide_ip_per_hour=_int("GUIDE_IP_PER_HOUR", 60),
        guide_max_chars=_int("GUIDE_MAX_CHARS", 500),
        guide_max_questions=_int("GUIDE_MAX_QUESTIONS", 3),
        guide_idle_minutes=_int("GUIDE_IDLE_MINUTES", 30),
        guide_public_dir=Path(_env("GUIDE_PUBLIC_DIR", str(REPO_ROOT / "data" / "public"))),
        guide_handoffs_file=Path(_env("GUIDE_HANDOFFS_FILE", str(REPO_ROOT / "data" / "runtime" / "guide_handoffs.jsonl"))),
    )
