"""示範收件案件（UI／UX 第五份 4.6 節，F-337～F-341）：收件是空的就從 data/intake_demo/ 載入 8 件。

- 樣板與文件由 scripts/make_intake_samples.py 產生（產物 commit 進 repo，執行時不需要產生器的套件）。
- 送件時間＝載入當下往前 days_ago 天、minutes_ago 分鐘；案件編號照 store.submit() 的格式 IN-MMDD-NNN，載入後流水號接著用。
- 載入時機：後端啟動（intake/api.py 的 router on_startup）、重置 Demo（intake/api.reset）。已有案件不動。
- 案件欄位跟 store.submit() 建的一樣，另加 files（文件清單，GET /api/intake/cases/{id}/files/{file} 取檔）。
"""
from __future__ import annotations

import copy
import json
import logging
from datetime import datetime, timedelta
from functools import lru_cache
from pathlib import Path

from . import store

DEMO_DIR = Path(__file__).resolve().parents[3] / "data" / "intake_demo"
FILES_DIR = DEMO_DIR / "files"
log = logging.getLogger("uvicorn.error")  # 跟 uvicorn 的 log 一起印出（「已載入示範收件 8 件」）


@lru_cache(maxsize=1)
def templates() -> list[dict]:
    path = DEMO_DIR / "cases.json"
    if not path.exists():
        return []
    return json.loads(path.read_text(encoding="utf-8"))["cases"]


def _fmt(t: datetime) -> str:
    return t.strftime("%Y-%m-%d %H:%M:%S")


def load(force: bool = False) -> int:
    """收件是空的（或 force）就載入示範案件；回載入件數。"""
    with store.LOCK:
        if store.CASES and not force:
            return 0
        tpl = templates()
        if not tpl:
            return 0
        base = datetime.now(store.TPE)
        order = sorted(tpl, key=lambda t: (t["days_ago"] * 1440 + t["minutes_ago"]), reverse=True)  # 舊的先，流水號照送件先後
        for t in order:
            store._seq += 1
            at = base - timedelta(days=t["days_ago"], minutes=t["minutes_ago"])
            case_id = f"IN-{at:%m%d}-{store._seq:03d}"
            nodes = []
            for i, n in enumerate(t["nodes"]):
                done = i < t["done"]
                done_at = at + timedelta(hours=3 + 20 * i) if done else None
                if done_at and done_at > base:
                    done_at = base - timedelta(minutes=5)
                nodes.append({"id": n["id"], "label": n["label"], "status": store.DONE if done else store.TODO,
                              "done_at": _fmt(done_at) if done_at else "", "by": t["done_by"] if done else ""})
            c = {"module": t["module"], "module_name": store.MODULE_NAMES.get(t["module"], t["module"]), "case_id": case_id,
                 "submitted_at": _fmt(at), "customer": t["customer"], "payload": copy.deepcopy(t["payload"]),
                 "internal": copy.deepcopy(t["internal"]), "nodes": nodes, "current": None, "referral": t.get("referral"),
                 "files": copy.deepcopy(t.get("files", []))}
            c["current"] = store._current(c)
            store.CASES[case_id] = c
            store.AUDIT.append({"at": _fmt(at), "ts": at.timestamp(), "case_id": case_id, "actor": "客戶", "action": "送件", "detail": c["module_name"]})
            for n in nodes:
                if n["status"] == store.DONE:
                    store.AUDIT.append({"at": n["done_at"], "ts": 0, "case_id": case_id, "actor": n["by"], "action": f"完成：{n['label']}", "detail": ""})
            if c["referral"]:
                store.AUDIT.append({"at": nodes[0]["done_at"] or _fmt(at), "ts": 0, "case_id": case_id, "actor": t["done_by"], "action": "轉授信審查", "detail": c["referral"]})
        store.write_audit("", "系統", "載入示範收件", f"{len(order)} 件")
        log.info("已載入示範收件 %d 件", len(order))
        return len(order)


_started = False


def startup() -> None:
    """後端啟動時呼叫一次（同一個行程再次觸發 startup 不重複載入，例如測試開多個 client）。"""
    global _started
    if not _started:
        _started = True
        load()


def file_path(case: dict, name: str) -> Path | None:
    """案件的文件（只認案件 files 清單裡的檔名，避免路徑穿越）。"""
    if not any(f.get("file") == name for f in case.get("files") or []):
        return None
    p = FILES_DIR / name
    return p if p.is_file() and p.resolve().parent == FILES_DIR.resolve() else None
