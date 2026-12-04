"""T-HN-027 合規檢查不經模型：backend/app/wealth/ 不得 import LLM 閘道或任何模型 SDK（AST 掃描＋實際載入檢查）。"""
import ast
import subprocess
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
WEALTH_DIR = BACKEND / "app" / "wealth"
FORBIDDEN = ("app.llm", "anthropic", "boto3", "botocore", "openai", "google.generativeai", "langchain")


def _imports(path: Path) -> list[str]:
    """回這個檔案 import 的模組絕對名稱（相對 import 換算成 app.wealth.* / app.*）。"""
    package = "app.wealth".split(".")
    names = []
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            names += [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                base = package[: len(package) - node.level + 1]
                mod = ".".join(base + ([node.module] if node.module else []))
                names.append(mod)
                if not node.module:  # from .. import llm
                    names += [f"{mod}.{a.name}" for a in node.names]
            else:
                names.append(node.module or "")
    return names


def _offending(name: str) -> bool:
    return any(name == f or name.startswith(f + ".") or name.startswith(f) and f == "langchain" for f in FORBIDDEN)


def test_T_HN_027_compliance_files_exist():
    assert list(WEALTH_DIR.glob("compliance*.py")), "找不到 backend/app/wealth/compliance*.py"


def test_T_HN_027_wealth_engine_does_not_import_llm_or_sdk():
    offenders = {}
    for path in sorted(WEALTH_DIR.rglob("*.py")):
        bad = [n for n in _imports(path) if _offending(n)]
        if bad:
            offenders[str(path.relative_to(BACKEND))] = bad
    assert not offenders, f"財管引擎不得 import LLM 閘道或模型 SDK：{offenders}"


def test_T_HN_027_import_resolver_catches_relative_llm_import(tmp_path):
    bad = tmp_path / "bad.py"
    bad.write_text("from ..llm import gateway\nfrom .. import llm\nimport boto3\n", encoding="utf-8")
    assert [n for n in _imports(bad) if _offending(n)] == ["app.llm", "app.llm", "boto3"]


def test_T_HN_027_loading_engine_does_not_load_llm_modules():
    code = ("import sys; import app.wealth.compliance, app.wealth.allocation, app.wealth.stress, "
            "app.wealth.planning, app.wealth.screening, app.wealth.numbers; "
            "print(','.join(m for m in sys.modules if m.startswith(('app.llm', 'anthropic', 'boto3', 'botocore'))))")
    out = subprocess.run([sys.executable, "-c", code], cwd=BACKEND, capture_output=True, text=True, check=True)
    assert out.stdout.strip() == ""
