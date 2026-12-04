"""T-HN-002 閘道唯一出口：除了 backend/app/llm/，程式碼裡不能直接 import 模型 SDK。

AWS 服務整合（鐵律 12）之後：boto3／botocore 另外允許在 AWS 服務閘道 backend/app/cloud/ 與
scripts/aws_*.py（設定、檢查腳本）；anthropic 等模型 SDK 仍然只能在 LLM 閘道。cloud 裡不能呼叫模型由 T-HN-030 檢查。
"""
import re
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
ALLOWED_DIR = "backend/app/llm/"
# boto3／botocore 額外允許的位置（T-HN-030 用同一份）
AWS_ALLOWED = ("backend/app/cloud/", "scripts/aws_")
AWS_SDK_PATTERN = re.compile(r"^\s*(import|from)\s+(boto3|botocore)\b", re.M)
NON_AWS_PATTERN = re.compile(r"^\s*(import|from)\s+(anthropic|openai|google\.generativeai|langchain\w*)\b", re.M)
PY_PATTERN = re.compile(r"^\s*(import|from)\s+(anthropic|boto3|botocore|openai|google\.generativeai|langchain\w*)\b", re.M)
JS_PATTERN = re.compile(r"""(from\s+|require\()\s*['"](@anthropic-ai/|@aws-sdk/client-bedrock|openai)""")


def tracked_code_files() -> list[str]:
    out = subprocess.run(["git", "ls-files", "--cached", "--others", "--exclude-standard"],
                         cwd=REPO, capture_output=True, text=True, check=True).stdout
    return [p for p in out.splitlines() if p.endswith((".py", ".ts", ".tsx", ".js", ".mjs"))]


def test_T_HN_002_only_gateway_imports_model_sdks():
    offenders = []
    for rel in tracked_code_files():
        if rel.startswith(ALLOWED_DIR) or rel.startswith("backend/tests/"):
            continue
        text = (REPO / rel).read_text(encoding="utf-8", errors="ignore")
        pattern = PY_PATTERN if rel.endswith(".py") else JS_PATTERN
        if rel.endswith(".py") and rel.startswith(AWS_ALLOWED):
            pattern = NON_AWS_PATTERN  # AWS 服務閘道可以用 boto3，但不能 import 其他模型 SDK
        if pattern.search(text):
            offenders.append(rel)
    assert not offenders, f"這些檔案繞過 LLM 閘道直接 import 模型 SDK：{offenders}"


def test_T_HN_002_gateway_does_not_import_sdk_in_mock_mode():
    """mock 模式不需要載入任何模型 SDK（離線 demo 保險）。"""
    code = ("import os, sys; os.environ['LLM_PROVIDER']='mock'; "
            "from app.llm.gateway import get_gateway; get_gateway(); "
            "print(','.join(m for m in ('anthropic','boto3') if m in sys.modules))")
    out = subprocess.run([sys.executable, "-c", code], cwd=REPO / "backend", capture_output=True, text=True, check=True)
    assert out.stdout.strip() == ""
