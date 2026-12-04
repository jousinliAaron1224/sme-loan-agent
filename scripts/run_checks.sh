#!/usr/bin/env bash
# 本機一次跑完所有自動化檢查（commit 前跑）：ARCHITECTURE 涵蓋檢查＋pytest（T-HN-001～006、008～015）＋檢索黃金集 recall@5。
# 用法：bash scripts/run_checks.sh
set -euo pipefail
cd "$(dirname "$0")/.."
python3 scripts/check_architecture.py
cd backend
PY=.venv/bin/python
[[ -x "${PY}" ]] || PY=python3
"${PY}" -m pytest -q
"${PY}" ../scripts/eval_kb.py | tail -1
