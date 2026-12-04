"""AWS 服務閘道自己的設定（鐵律 12）。

刻意不改 `backend/app/config.py`：雲端相關的環境變數都在這裡讀。空字串一律當作沒設定
（.env 寫了欄位沒填值時，docker compose 會給空字串）。

| 環境變數 | 用途 |
|---|---|
| CLOUD_MODE | mock／aws，沒填＝mock（完全離線） |
| CLOUD_DISABLE | 逗號分隔，強制用 mock 的服務，例如 `comprehend,transcribe` |
| S3_BUCKET | scripts/aws_setup.py 建的私有 bucket（Transcribe 暫存用） |
| BEDROCK_GUARDRAIL_ID／BEDROCK_GUARDRAIL_VERSION | scripts/aws_setup.py 建的 Guardrail |
| TRANSCRIBE_LANGUAGE | 沒填＝zh-TW |
| AWS_REGION | 沿用 LLM 閘道同一個（沒填＝AWS_DEFAULT_REGION，再沒有＝us-east-1） |
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
FIXTURES_DIR = REPO_ROOT / "data" / "demo" / "fixtures"
CACHE_DIR = REPO_ROOT / "data" / "cache"

# 服務代號（CLOUD_DISABLE 用這些名字）→ 步驟面板／狀態列的標籤
SERVICES = {
    "s3": "S3",
    "transcribe": "Transcribe",
    "guardrails": "Guardrails",
    "comprehend": "Comprehend",
}


def _env(name: str, default: str = "") -> str:
    value = os.getenv(name, "")
    return value.strip() if value.strip() else default


@dataclass(frozen=True)
class CloudSettings:
    mode: str = "mock"
    disabled: frozenset[str] = frozenset()
    s3_bucket: str = ""
    guardrail_id: str = ""
    guardrail_version: str = ""
    transcribe_language: str = "zh-TW"
    region: str = "us-east-1"
    fixtures_dir: Path = FIXTURES_DIR
    cache_dir: Path = CACHE_DIR
    wealth_dir: Path = field(default_factory=lambda: Path(_env("WEALTH_DIR", str(REPO_ROOT / "data" / "wealth"))))

    def service_mode(self, service: str) -> str:
        """某個服務實際用 aws 還是 mock。Transcribe 要靠 S3 暫存，所以 S3 關掉時 Transcribe 也是 mock。"""
        if self.mode != "aws" or service in self.disabled:
            return "mock"
        if service == "transcribe" and "s3" in self.disabled:
            return "mock"
        return "aws"


def load_env_file(path: Path | None = None) -> list[str]:
    """給 scripts/aws_*.py 用：讀 repo 根目錄的 .env 放進環境變數（已經有值的不覆蓋）。

    回傳讀到的欄位**名稱**（不回傳值，呼叫端也不能印值）。應用程式本身由 docker compose 的 env_file 讀 .env。
    """
    path = path or (REPO_ROOT / ".env")
    names: list[str] = []
    if not path.is_file():
        return names
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, _, value = line.partition("=")
        name = name.strip().removeprefix("export ").strip()
        value = value.strip().strip('"').strip("'")
        if name and value and not os.environ.get(name, "").strip():
            os.environ[name] = value
            names.append(name)
    return names


def load_cloud_settings() -> CloudSettings:
    mode = _env("CLOUD_MODE", "mock").lower()
    if mode not in ("mock", "aws"):
        mode = "mock"  # 寫錯就當 mock（demo 穩定優先）；狀態列會顯示目前模式
    disabled = frozenset(s.strip().lower() for s in _env("CLOUD_DISABLE").split(",") if s.strip())
    return CloudSettings(
        mode=mode,
        disabled=disabled,
        s3_bucket=_env("S3_BUCKET"),
        guardrail_id=_env("BEDROCK_GUARDRAIL_ID"),
        guardrail_version=_env("BEDROCK_GUARDRAIL_VERSION", "DRAFT") if _env("BEDROCK_GUARDRAIL_ID") else "",
        transcribe_language=_env("TRANSCRIBE_LANGUAGE", "zh-TW"),
        region=_env("AWS_REGION", _env("AWS_DEFAULT_REGION", "us-east-1")),
    )
