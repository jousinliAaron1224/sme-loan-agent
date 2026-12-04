"""F-36：檢查每個 AWS 服務能不能用（每個服務一次最便宜的唯讀呼叫）。

印出表格「服務｜可用／被擋／未設定／憑證過期」。**絕不印出憑證值**（T-HN-036）：
只印服務名稱、狀態與 AWS 回的錯誤代碼。檢查內容跟畫面狀態列的「重新檢查」共用 backend/app/cloud/checks.py。

用法（repo 根目錄）：python scripts/aws_check.py
"""
from __future__ import annotations

import dataclasses
import sys
from pathlib import Path
from typing import Any, Callable

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "backend"))

from app.cloud import Cloud  # noqa: E402
from app.cloud.checks import CHECKS, check_service  # noqa: E402
from app.cloud.config import load_cloud_settings, load_env_file  # noqa: E402

ORDER = ("sts", "bedrock", "s3", "transcribe", "guardrails", "comprehend")


def run_checks(client_factory: Callable[[str], Any] | None = None) -> list[dict[str, Any]]:
    settings = dataclasses.replace(load_cloud_settings(), mode="aws", disabled=frozenset())
    cloud = Cloud(settings=settings, client_factory=client_factory)
    rows = []
    sts = check_service("sts", cloud)
    rows.append(sts)
    for key in ORDER[1:]:
        if sts["state"] in ("expired", "not_configured"):
            # 憑證本身就有問題時，其他服務不用再試（結果都一樣）
            rows.append({"service": key, "label": CHECKS[key][0], "state": sts["state"],
                         "state_label": sts["state_label"], "message": "同上（憑證）"})
            continue
        rows.append(check_service(key, cloud))
    return rows


def main(argv: list[str] | None = None, client_factory: Callable[[str], Any] | None = None,
         out: Callable[[str], None] = print) -> int:
    loaded = load_env_file()
    if loaded:
        out(f"已從 .env 讀取 {len(loaded)} 個欄位（不顯示值）")
    rows = run_checks(client_factory)
    width = max(len(r["label"]) for r in rows) + 2
    out(f"{'服務'.ljust(width)}｜狀態｜說明")
    for r in rows:
        out(f"{r['label'].ljust(width)}｜{r['state_label']}｜{r['message']}")
    disabled = [r["service"] for r in rows if r["state"] == "denied" and r["service"] in ("s3", "transcribe", "guardrails", "comprehend")]
    if disabled:
        out(f"建議：.env 加 CLOUD_DISABLE={','.join(disabled)}（被擋的服務改用示範模式）")
    if any(r["state"] == "expired" for r in rows):
        out("憑證過期：照 docs/aws-setup.md 第 8 步換掉 .env 的三行憑證。")
    return 0 if rows[0]["state"] == "ok" else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
