"""授信假資料的讀取：data/credit/*.json（格式見 docs/plan-credit-memo.md 第 3 節）＋ seed 的企業客戶資料。

全部唯讀；授信報告狀態不存在這裡（由主對話的 report 管）。
- 授信資料夾預設 data/credit，可用環境變數 CREDIT_DATA_DIR 改。
- seed 資料夾預設 data/seed，可用環境變數 DATA_DIR 改（跟 bank store 同一個設定）。
store 內部保留身分證字號、統編原值；工具回傳前要用 masking.mask_obj 遮罩（鐵律 16）。
"""
from __future__ import annotations

import copy
import json
import os
import threading
from pathlib import Path
from typing import Any

from ..config import REPO_ROOT

DEFAULT_AS_OF = "2026-11-30"
CREDIT_FILES = ("cases", "borrowers", "financials_3y", "vat_401", "account_monthly", "jcic_mock",
                "external_mock", "collateral", "policy_credit")
SEED_FILES = ("customers", "loans", "financials", "accounts")


class CreditError(ValueError):
    """授信引擎的業務錯誤（找不到案件、資料不齊…），訊息會回給 Agent。"""


def _items(raw: Any) -> list[dict]:
    """陣列檔有兩種寫法：直接是 list，或 {"note":..., "items":[...]}。"""
    if isinstance(raw, list):
        return raw
    if isinstance(raw, dict) and isinstance(raw.get("items"), list):
        return raw["items"]
    raise CreditError("資料格式不對：應該是陣列或含 items 的物件")


def apply_override(case: dict, case_override: dict | None) -> dict:
    """回套過 case_override 的案件副本（不動原資料）。

    case_override 例：{"secured": True, "collateral_ids": ["CL-B006-TD"]}、{"requested_amount": 3500000}。
    """
    merged = copy.deepcopy(case)
    for k, v in (case_override or {}).items():
        merged[k] = copy.deepcopy(v)
    return merged


class CreditStore:
    def __init__(self, data_dir: Path | str, seed_dir: Path | str):
        self.data_dir = Path(data_dir)
        self.seed_dir = Path(seed_dir)
        self.lock = threading.RLock()
        self.reload()

    # ---- 載入 ----
    def reload(self) -> None:
        with self.lock:
            raw: dict[str, Any] = {}
            for name in CREDIT_FILES:
                path = self.data_dir / f"{name}.json"
                if not path.exists():
                    raise CreditError(f"找不到授信資料檔 {path}")
                raw[name] = json.loads(path.read_text(encoding="utf-8"))
            seed: dict[str, Any] = {}
            for name in SEED_FILES:
                path = self.seed_dir / f"{name}.json"
                seed[name] = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
            self.policy: dict = raw["policy_credit"]
            self.as_of: str = str(self.policy.get("as_of") or DEFAULT_AS_OF)
            self._cases = _items(raw["cases"])
            self._borrowers = {b["customer_id"]: b for b in _items(raw["borrowers"])}
            self._fin = _items(raw["financials_3y"])
            self._vat = _items(raw["vat_401"])
            self._monthly = _items(raw["account_monthly"])
            self._jcic = {j["customer_id"]: j for j in _items(raw["jcic_mock"])}
            self._external = {e["customer_id"]: e for e in _items(raw["external_mock"])}
            self._collateral = {c["collateral_id"]: c for c in _items(raw["collateral"])}
            self._customers = {c["customer_id"]: c for c in _items(seed["customers"])}
            self._loans = _items(seed["loans"])
            self._seed_fin = _items(seed["financials"])

    # ---- 查詢（全部回副本，呼叫端改了也不影響 store） ----
    def cases(self) -> list[dict]:
        return copy.deepcopy(self._cases)

    def case(self, case_id: str) -> dict:
        for c in self._cases:
            if c["case_id"] == case_id:
                return copy.deepcopy(c)
        raise CreditError(f"找不到授信案件 {case_id}")

    def merged_case(self, case_id: str, case_override: dict | None = None) -> dict:
        return apply_override(self.case(case_id), case_override)

    def borrower(self, customer_id: str) -> dict:
        b = self._borrowers.get(customer_id)
        if b is None:
            raise CreditError(f"找不到借戶 {customer_id}")
        return copy.deepcopy(b)

    def customer(self, customer_id: str) -> dict:
        c = self._customers.get(customer_id)
        if c is None:
            raise CreditError(f"找不到客戶 {customer_id}")
        return copy.deepcopy(c)

    def financials(self, cid: str) -> list[dict]:
        rows = sorted((f for f in self._fin if f["customer_id"] == cid), key=lambda f: f["year"])
        if not rows:
            raise CreditError(f"找不到 {cid} 的財報")
        return copy.deepcopy(rows)

    def seed_financials(self, cid: str) -> list[dict]:
        return copy.deepcopy(sorted((f for f in self._seed_fin if f["customer_id"] == cid), key=lambda f: f["year"]))

    def vat(self, cid: str) -> list[dict]:
        return copy.deepcopy(sorted((v for v in self._vat if v["customer_id"] == cid),
                                    key=lambda v: (v["year"], v["bimonth"])))

    def monthly(self, cid: str) -> list[dict]:
        return copy.deepcopy(sorted((m for m in self._monthly if m["customer_id"] == cid), key=lambda m: m["month"]))

    def jcic(self, cid: str) -> dict:
        j = self._jcic.get(cid)
        if j is None:
            raise CreditError(f"找不到 {cid} 的模擬聯徵資料")
        return copy.deepcopy(j)

    def external(self, cid: str) -> dict:
        e = self._external.get(cid)
        if e is None:
            raise CreditError(f"找不到 {cid} 的模擬外部資料")
        return copy.deepcopy(e)

    def collaterals(self, ids: list[str]) -> list[dict]:
        out = []
        for i in ids or []:
            c = self._collateral.get(i)
            if c is None:
                raise CreditError(f"找不到擔保品 {i}")
            out.append(copy.deepcopy(c))
        return out

    def customer_collaterals(self, cid: str) -> list[dict]:
        return copy.deepcopy([c for c in self._collateral.values() if c["customer_id"] == cid])

    def bank_loans(self, cid: str) -> list[dict]:
        return copy.deepcopy([ln for ln in self._loans if ln["customer_id"] == cid])


_STORE: CreditStore | None = None
_STORE_KEY: tuple[Path, Path] | None = None


def _env_dir(name: str, default: Path) -> Path:
    value = os.getenv(name, "")
    return Path(value) if value.strip() else default


def credit_dir() -> Path:
    return _env_dir("CREDIT_DATA_DIR", REPO_ROOT / "data" / "credit")


def seed_dir() -> Path:
    return _env_dir("DATA_DIR", REPO_ROOT / "data" / "seed")


def get_credit_store() -> CreditStore:
    """全程式共用一份（快取）；CREDIT_DATA_DIR 或 DATA_DIR 變了就重新載入。"""
    global _STORE, _STORE_KEY
    key = (credit_dir(), seed_dir())
    if _STORE is None or _STORE_KEY != key:
        _STORE = CreditStore(*key)
        _STORE_KEY = key
    return _STORE
