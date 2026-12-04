"""T-HN-006 沒有洩漏金鑰：repo 裡沒有 .env、沒有看起來像金鑰的字串。"""
import re
import subprocess
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
PATTERNS = {
    "AWS access key": re.compile(r"\b(AKIA|ASIA)[0-9A-Z]{16}\b"),
    "Anthropic key": re.compile(r"sk-ant-[A-Za-z0-9_\-]{10,}"),
    "OpenAI-like key": re.compile(r"\bsk-[A-Za-z0-9]{32,}\b"),
    "GitHub token": re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}\b"),
    "private key": re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    "secret assignment": re.compile(r"(?im)^\s*(AWS_SECRET_ACCESS_KEY|AWS_SESSION_TOKEN|ANTHROPIC_API_KEY)[ \t]*=[ \t]*[^\s#]+"),
}


def repo_files() -> list[str]:
    out = subprocess.run(["git", "ls-files", "--cached", "--others", "--exclude-standard"],
                         cwd=REPO, capture_output=True, text=True, check=True).stdout
    return [p for p in out.splitlines() if p]


def test_T_HN_006_no_env_file_in_repo():
    bad = [p for p in repo_files() if Path(p).name.startswith(".env") and Path(p).name != ".env.example"]
    assert not bad, f"不能 commit：{bad}"


def test_T_HN_006_no_secret_like_strings():
    hits = []
    for rel in repo_files():
        path = REPO / rel
        if not path.is_file() or path.stat().st_size > 5_000_000:
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        for label, pattern in PATTERNS.items():
            if pattern.search(text):
                hits.append(f"{rel}: {label}")
    assert not hits, f"疑似金鑰：{hits}"


def test_T_HN_006_env_example_has_names_only():
    for line in (REPO / ".env.example").read_text(encoding="utf-8").splitlines():
        if line.strip() and not line.lstrip().startswith("#"):
            name, _, value = line.partition("=")
            assert value.strip() == "", f".env.example 只能放欄位名稱：{name}"
