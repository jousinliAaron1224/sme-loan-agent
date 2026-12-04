"""流程 C 的記憶體 store（README 15.3）：從 data/compliance/ 載入，按「重置 Demo」回初始狀態。

- 資料夾預設 data/compliance，可用環境變數 COMPLIANCE_DIR 改（測試用 tmp_path）。
- 檔案：cases.json、reg_feed.json、obligations.json、policy_compliance.json、departments.json；
  陣列檔可以直接是 list，或 {"note":..., "items":[...]}。**檔案不存在就當空的**，不讓 app 啟動失敗。
- 範例案件的 v1 由 extract.sample_pages(case_id) 建（PDF 抽文字；圖片讀 fixture）。
- 禁用語主清單（banned_phrases）與貨架（shelf）從財管資料夾讀（WEALTH_DIR，預設 data/wealth）：
  policy.json 的 banned_phrases、products.json 的 items；不複製一份。
- 不 import LLM 閘道或模型 SDK（T-HN-077）。
"""
from __future__ import annotations

import json
import os
import re
import threading
from dataclasses import fields
from datetime import date, datetime
from pathlib import Path
from typing import Any

from ..config import REPO_ROOT
from ..wealth.store import wealth_dir
from .extract import file_kind, sample_pages, split_text
from .types import Notice, Opinion, RegUpdate, ReviewCase, Version

STATUS_ALIASES = {"待審": "pending", "AI 初審完成": "ai_done", "AI初審完成": "ai_done", "待核決": "awaiting_sign",
                  "已核決": "signed"}


def compliance_dir() -> Path:
    value = os.getenv("COMPLIANCE_DIR", "")
    return Path(value) if value.strip() else REPO_ROOT / "data" / "compliance"


def _load(path: Path, default: Any) -> Any:
    if not path.is_file():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except ValueError:
        return default


def _items(raw: Any) -> list:
    if isinstance(raw, list):
        return raw
    if isinstance(raw, dict) and isinstance(raw.get("items"), list):
        return raw["items"]
    return []


def _pick(cls, d: dict) -> dict:
    names = {f.name for f in fields(cls)}
    return {k: v for k, v in d.items() if k in names}


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _next_id(existing: list[str], prefix: str, width: int) -> str:
    nums = [int(m.group(1)) for x in existing if (m := re.fullmatch(rf"{re.escape(prefix)}(\d+)", x or ""))]
    return f"{prefix}{(max(nums) + 1 if nums else 1):0{width}d}"


class ComplianceStore:
    def __init__(self, data_dir: Path | str | None = None):
        self.data_dir = Path(data_dir) if data_dir else compliance_dir()
        self.lock = threading.RLock()
        self.reset()

    # ---- 載入／重置 ----
    def reset(self) -> None:
        with self.lock:
            d = self.data_dir
            self._policy: dict = _load(d / "policy_compliance.json", {}) or {}
            deps = _items(_load(d / "departments.json", []))
            self._departments: list[str] = [str(x.get("name") if isinstance(x, dict) else x) for x in deps]
            self._obligations: list[dict] = [x for x in _items(_load(d / "obligations.json", [])) if isinstance(x, dict)]
            self._regs: list[RegUpdate] = []
            for r in _items(_load(d / "reg_feed.json", [])):
                if isinstance(r, dict) and r.get("reg_id"):
                    self._regs.append(RegUpdate(**{"source": "", "title": "", "date": "", "full_text": "",
                                                   **_pick(RegUpdate, r), "obligations": [], "affected_products": []}))
            self._cases: list[ReviewCase] = []
            for c in _items(_load(d / "cases.json", [])):
                if isinstance(c, dict) and c.get("case_id"):
                    self._cases.append(self._case_from(c))
            self._notices: list[Notice] = []
            self._wealth_cache: dict[str, Any] = {}

    def _case_from(self, c: dict) -> ReviewCase:
        base = _pick(ReviewCase, c)
        for k in ("versions", "findings", "opinion"):
            base.pop(k, None)
        base.setdefault("title", c.get("case_id"))
        base.setdefault("doc_type", "other")
        base.setdefault("submitter_dept", "")
        base.setdefault("purpose", "")
        base.setdefault("submitted_on", "")
        base["status"] = STATUS_ALIASES.get(str(base.get("status") or "pending"), base.get("status") or "pending")
        if "file_kind" not in c:
            base["file_kind"] = file_kind(str(c.get("file") or "")) if c.get("file") else "text"
            if base["file_kind"] == "docx":
                base["file_kind"] = "text"
        case = ReviewCase(**base)
        if isinstance(c.get("opinion"), dict):
            case.opinion = Opinion(**_pick(Opinion, c["opinion"]))
        try:
            pages = sample_pages(case.case_id, self.data_dir)
        except Exception:
            pages = []
        if pages:
            case.versions.append(Version(no=1, source="sample", pages=pages, created_at=case.submitted_on or _now()))
        if case.status == "signed":
            case.locked = True
        return case

    # ---- 送審案件 ----
    def cases(self) -> list[ReviewCase]:
        return list(self._cases)

    def case(self, case_id: str) -> ReviewCase:
        for c in self._cases:
            if c.case_id == case_id:
                return c
        raise KeyError(case_id)

    def create_case(self, title: str, doc_type: str, submitter_dept: str, purpose: str, *,
                    pages: list[str] | None = None, text: str | None = None, file_id: str | None = None,
                    source_workflow: str = "manual", file_kind: str | None = None,
                    doc_type_by: str = "rule") -> ReviewCase:
        with self.lock:
            case_id = _next_id([c.case_id for c in self._cases], "CP-", 3)
            if pages is None and text is not None:
                pages = split_text(text)
            source = "upload" if file_id else "paste"
            kind = file_kind or ("text" if file_id is None else "pdf")
            case = ReviewCase(case_id=case_id, title=title, doc_type=doc_type or "other", submitter_dept=submitter_dept,
                              purpose=purpose, submitted_on=date.today().isoformat(), file=file_id or "",
                              file_kind=kind, source_workflow=source_workflow, doc_type_by=doc_type_by)
            if pages is not None:
                case.versions.append(Version(no=1, source=source, pages=list(pages), created_at=_now(), file_id=file_id))
            self._cases.append(case)
            return case

    def add_version(self, case_id: str, pages: list[str], source: str, note: str = "",
                    file_id: str | None = None) -> Version:
        with self.lock:
            case = self.case(case_id)
            v = Version(no=len(case.versions) + 1, source=source, pages=list(pages), created_at=_now(), note=note,
                        file_id=file_id)
            case.versions.append(v)
            return v

    def next_finding_id(self, case_id: str) -> str:
        """F-CP001-03：案號去掉連字號＋兩位數流水號（接在這個案件既有的發現之後）。"""
        case = self.case(case_id)
        prefix = f"F-{case_id.replace('-', '')}-"
        return _next_id([f.finding_id for f in case.findings], prefix, 2)

    # ---- 法規異動 ----
    def reg_updates(self) -> list[RegUpdate]:
        return list(self._regs)

    def reg(self, reg_id: str) -> RegUpdate:
        for r in self._regs:
            if r.reg_id == reg_id:
                return r
        raise KeyError(reg_id)

    def add_reg(self, source: str, title: str, full_text: str, date: str | None = None, url: str = "") -> RegUpdate:
        with self.lock:
            reg_id = _next_id([r.reg_id for r in self._regs], "RF-", 2)
            r = RegUpdate(reg_id=reg_id, source=source, title=title, date=date or _today(), full_text=full_text,
                          url=url, is_mock=False)
            self._regs.append(r)
            return r

    def obligation_registry(self) -> list[dict]:
        return list(self._obligations)

    @property
    def policy(self) -> dict:
        return self._policy

    @property
    def departments(self) -> list[str]:
        return list(self._departments)

    # ---- 通報單 ----
    @property
    def notices(self) -> list[Notice]:
        return self._notices

    def add_notice(self, notice: Notice) -> Notice:
        with self.lock:
            self._notices.append(notice)
            return notice

    def next_notice_id(self, reg_id: str) -> str:
        prefix = f"RN-{reg_id.replace('-', '')}-"
        return _next_id([n.notice_id for n in self._notices], prefix, 2)

    # ---- 財管資料（禁用語主清單、貨架；唯讀） ----
    def _wealth(self, name: str) -> Any:
        if name not in self._wealth_cache:
            self._wealth_cache[name] = _load(wealth_dir() / f"{name}.json", {})
        return self._wealth_cache[name]

    @property
    def banned_phrases(self) -> list[str]:
        """data/wealth/policy.json 的 banned_phrases（禁用語主清單，只有這一份）。"""
        return [str(x) for x in (self._wealth("policy") or {}).get("banned_phrases") or []]

    @property
    def shelf(self) -> list[dict]:
        """data/wealth/products.json 的商品（貨架）。"""
        return [p for p in _items(self._wealth("products")) if isinstance(p, dict)]


def _today() -> str:
    return date.today().isoformat()


_STORE: ComplianceStore | None = None
_STORE_DIR: Path | None = None
_LOCK = threading.Lock()


def get_store() -> ComplianceStore:
    """全程式共用一份；COMPLIANCE_DIR 變了就重新載入。reset() 回到 data/compliance/ 的初始狀態。"""
    global _STORE, _STORE_DIR
    folder = compliance_dir()
    with _LOCK:
        if _STORE is None or _STORE_DIR != folder:
            _STORE = ComplianceStore(folder)
            _STORE_DIR = folder
        return _STORE
