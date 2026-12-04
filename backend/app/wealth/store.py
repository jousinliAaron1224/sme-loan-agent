"""財管假資料的讀取：data/wealth/*.json（格式見 docs/plan-wealth-proposal.md 第 2 節）。

全部唯讀；建議書狀態不存在這裡（由主對話的 proposal 管）。
資料夾預設 data/wealth，可用環境變數 WEALTH_DIR 改（測試用 backend/tests/fixtures/wealth/）。
"""
from __future__ import annotations

import json
import os
import threading
from datetime import date
from pathlib import Path
from typing import Any

from ..config import REPO_ROOT

DEFAULT_AS_OF = "2026-11-30"
DEPOSIT_ID = "deposit"                 # holdings.json 裡存款的 product_id
STRUCTURED_MONTHLY_RETURN = 0.015 / 12  # 結構型商品（WP-023）固定每月報酬，工程預設（計畫 2.1）
WEALTH_FILES = ("clients", "holdings", "products", "market_monthly", "policy", "scenarios")
OPTIONAL_FILES = ("advisors",)


class WealthError(ValueError):
    """財管引擎的業務錯誤（找不到客戶、權重加總不對…），訊息會回給 Agent。"""


def _items(raw: Any) -> list[dict]:
    """陣列檔有兩種寫法：直接是 list，或 {"note":..., "items":[...]}。"""
    if isinstance(raw, list):
        return raw
    if isinstance(raw, dict) and isinstance(raw.get("items"), list):
        return raw["items"]
    raise WealthError("資料格式不對：應該是陣列或含 items 的物件")


class WealthStore:
    def __init__(self, data_dir: Path | str):
        self.data_dir = Path(data_dir)
        self.lock = threading.RLock()
        self.reload()

    # ---- 載入 ----
    def reload(self) -> None:
        with self.lock:
            raw: dict[str, Any] = {}
            for name in WEALTH_FILES:
                path = self.data_dir / f"{name}.json"
                if not path.exists():
                    raise WealthError(f"找不到財管資料檔 {path}")
                raw[name] = json.loads(path.read_text(encoding="utf-8"))
            for name in OPTIONAL_FILES:
                path = self.data_dir / f"{name}.json"
                raw[name] = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
            self._raw = raw
            self._clients: list[dict] = _items(raw["clients"])
            self._holdings: list[dict] = _items(raw["holdings"])
            self._products: list[dict] = _items(raw["products"])
            self._advisors: list[dict] = _items(raw["advisors"]) if raw["advisors"] else []
            self.policy: dict = raw["policy"]
            self.scenarios: dict = raw["scenarios"]
            market = raw["market_monthly"]
            self.months: list[str] = list(market["months"])
            self.index_series: dict[str, list[float]] = market["series"]
            self.fx_series: dict[str, list[float]] = market.get("fx", {})
            self._product_by_id = {p["product_id"]: p for p in self._products}
            self._returns_cache: dict[str, list[float]] = {}
            self.as_of: str = next((r["as_of"] for r in raw.values() if isinstance(r, dict) and r.get("as_of")),
                                   DEFAULT_AS_OF)

    @property
    def as_of_date(self) -> date:
        return date.fromisoformat(self.as_of)

    # ---- 查詢 ----
    def clients(self) -> list[dict]:
        return self._clients

    def client(self, cid: str) -> dict:
        for c in self._clients:
            if c["customer_id"] == cid:
                return c
        raise WealthError(f"找不到客戶 {cid}")

    def advisors(self) -> list[dict]:
        return self._advisors

    def holdings(self, cid: str) -> list[dict]:
        self.client(cid)  # 客戶不存在就丟錯
        return [h for h in self._holdings if h["customer_id"] == cid]

    def products(self) -> list[dict]:
        return self._products

    def product(self, pid: str) -> dict:
        p = self._product_by_id.get(pid)
        if p is None:
            raise WealthError(f"找不到商品 {pid}")
        return p

    # ---- 報酬序列（台幣、月） ----
    def index_returns(self, index_id: str) -> list[float]:
        if index_id not in self.index_series:
            raise WealthError(f"找不到指數 {index_id}")
        return self.index_series[index_id]

    def fx_returns(self, pair: str = "USDTWD") -> list[float]:
        return self.fx_series.get(pair) or [0.0] * len(self.months)

    def _to_twd(self, series: list[float], currency: str) -> list[float]:
        if currency == "USD":
            fx = self.fx_returns("USDTWD")
            return [(1 + r) * (1 + f) - 1 for r, f in zip(series, fx)]
        return list(series)

    def deposit_returns(self, currency: str = "TWD") -> list[float]:
        """存款（holdings 的 product_id="deposit"）用貨幣市場指數近似，不扣費用。"""
        base = self.index_returns("USD_MM" if currency == "USD" else "TWD_MM")
        return self._to_twd(base, currency)

    def product_returns(self, pid: str) -> list[float]:
        """商品台幣月報酬＝(1+指數)×(1+匯率變化，美元商品才乘)−1−經理費/12；結構型固定每月 0.015/12。"""
        if pid == DEPOSIT_ID:
            return self.deposit_returns("TWD")
        with self.lock:
            if pid not in self._returns_cache:
                p = self.product(pid)
                if p.get("asset_class") == "structured":
                    series = [STRUCTURED_MONTHLY_RETURN] * len(self.months)
                else:
                    fee = float((p.get("fees") or {}).get("management_pct") or 0) / 100 / 12
                    series = [r - fee for r in self._to_twd(self.index_returns(p["index_id"]), p.get("currency", "TWD"))]
                self._returns_cache[pid] = series
            return self._returns_cache[pid]


_STORE: WealthStore | None = None
_STORE_DIR: Path | None = None


def wealth_dir() -> Path:
    value = os.getenv("WEALTH_DIR", "")
    return Path(value) if value.strip() else REPO_ROOT / "data" / "wealth"


def get_wealth_store() -> WealthStore:
    """全程式共用一份（快取）；WEALTH_DIR 變了就重新載入。"""
    global _STORE, _STORE_DIR
    folder = wealth_dir()
    if _STORE is None or _STORE_DIR != folder:
        _STORE = WealthStore(folder)
        _STORE_DIR = folder
    return _STORE
