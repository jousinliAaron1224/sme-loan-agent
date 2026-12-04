#!/usr/bin/env python3
"""檢查 ARCHITECTURE.md 的目錄地圖是否涵蓋 repo 裡每一個 git 追蹤的檔案與資料夾。

用法：在 repo 任何位置執行 `python scripts/check_architecture.py`；有問題時結束碼為 1。
格式：目錄地圖（標題含「目錄地圖」的那一節）裡的表格，第一欄是 `完整路徑`。
      資料夾一列的任一欄含 [整批] 時，該資料夾底下的檔案不用逐一列出（程式碼檔除外）。
"""
import re
import subprocess
import sys
from pathlib import Path, PurePosixPath

DOC_NAME = "ARCHITECTURE.md"
MAP_HEADING = "目錄地圖"
BULK_MARK = "[整批]"
CODE_EXT = {".py", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".go", ".rs",
            ".java", ".kt", ".rb", ".php", ".cs", ".c", ".cpp", ".h", ".sh", ".sql",
            ".vue", ".svelte"}
# 拆出去的架構文件也算在目錄地圖裡
EXTRA_DOCS_GLOB = "docs/architecture/*.md"


def repo_root() -> Path:
    out = subprocess.run(["git", "rev-parse", "--show-toplevel"],
                         capture_output=True, text=True, check=True).stdout.strip()
    return Path(out)


def tracked_files() -> list[str]:
    out = subprocess.run(["git", "ls-files", "-z"], capture_output=True, check=True).stdout
    return [p for p in out.decode("utf-8").split("\0") if p]


def map_rows(text: str) -> list[list[str]]:
    """回傳「目錄地圖」一節裡所有表格列（已切成欄位）。"""
    rows, in_map, map_level = [], False, 0
    for line in text.splitlines():
        m = re.match(r"^(#+)\s", line)
        if m:
            level = len(m.group(1))
            if MAP_HEADING in line:
                in_map, map_level = True, level
                continue
            if in_map and level <= map_level:
                in_map = False
        if in_map and line.lstrip().startswith("|"):
            rows.append([c.strip() for c in line.strip().strip("|").split("|")])
    return rows


def main() -> int:
    root = repo_root()
    doc_paths = [root / DOC_NAME] + sorted(root.glob(EXTRA_DOCS_GLOB))
    if not doc_paths[0].exists():
        print(f"缺少 {DOC_NAME}")
        return 1
    rows = []
    for p in doc_paths:
        rows += map_rows(p.read_text(encoding="utf-8"))
    if not rows:
        print(f"{DOC_NAME} 找不到「{MAP_HEADING}」一節的表格")
        return 1

    listed, bulk = set(), set()
    for cells in rows:
        m = re.fullmatch(r"`([^`]+)`", cells[0]) if cells else None
        if not m:
            continue  # 表頭、分隔線或非路徑的列
        path = m.group(1).rstrip("/")
        listed.add(path)
        if any(BULK_MARK in c for c in cells):
            bulk.add(path)

    files = tracked_files()
    dirs = {str(d) for f in files for d in PurePosixPath(f).parents if str(d) != "."}

    def under_bulk(p: str) -> bool:
        return any(p.startswith(b + "/") for b in bulk)

    errors = []
    for d in sorted(dirs):
        if d not in listed and not under_bulk(d):
            errors.append(f"資料夾沒寫到：{d}/")
    for f in files:
        if f not in listed and not under_bulk(f):
            errors.append(f"檔案沒寫到：{f}")
        if f not in listed and under_bulk(f) and PurePosixPath(f).suffix.lower() in CODE_EXT:
            errors.append(f"[整批] 資料夾裡有程式碼，請逐檔列出：{f}")
    for p in sorted(listed):
        if not (root / p).exists():
            errors.append(f"寫到但已經不存在：{p}")

    if errors:
        print(f"{DOC_NAME} 跟程式不一致（{len(errors)} 項）：")
        print("\n".join("  - " + e for e in errors))
        return 1
    print(f"{DOC_NAME} 涵蓋全部 {len(files)} 個檔案、{len(dirs)} 個資料夾")
    return 0


if __name__ == "__main__":
    sys.exit(main())
