"""讀 data/ 的模擬資料。products.json 等每次檔案有改就重讀（改 json 畫面跟著變）。"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from ..config import DATA_DIR

_cache: dict[Path, tuple[float, Any]] = {}


def load(rel: str) -> Any:
    path = DATA_DIR / rel
    mtime = path.stat().st_mtime
    hit = _cache.get(path)
    if hit is None or hit[0] != mtime:
        hit = (mtime, json.loads(path.read_text(encoding="utf-8")))
        _cache[path] = hit
    return hit[1]


def _rows(name: str, cid: str) -> list[dict]:
    return [r for r in load(f"credit/{name}.json")["items"] if r["customer_id"] == cid]


def policy() -> dict:
    return load("credit/policy_credit.json")


def cases() -> list[dict]:
    return load("credit/cases.json")["items"]


def case(case_id: str) -> dict:
    for c in cases():
        if c["case_id"] == case_id:
            return dict(c)
    raise KeyError(case_id)


def borrower(cid: str) -> dict:
    return _rows("borrowers", cid)[0]


def financials(cid: str) -> list[dict]:
    return sorted(_rows("financials_3y", cid), key=lambda r: r["year"])


def vat(cid: str) -> list[dict]:
    return _rows("vat_401", cid)


def monthly(cid: str) -> list[dict]:
    return sorted(_rows("account_monthly", cid), key=lambda r: r["month"])


def jcic(cid: str) -> dict:
    return _rows("jcic_mock", cid)[0]


def external(cid: str) -> dict:
    return _rows("external_mock", cid)[0]


def collateral(ids: list[str]) -> list[dict]:
    return [c for c in load("credit/collateral.json")["items"] if c["collateral_id"] in ids]


def collateral_of(cid: str) -> list[dict]:
    return _rows("collateral", cid)


def products() -> list[dict]:
    return load("products/products.json")["items"]


def product(code: str | None) -> dict | None:
    return next((p for p in products() if p["code"] == code), None)


def purpose_labels() -> dict:
    return load("products/products.json")["purpose_labels"]


def documents_plain() -> dict[str, dict]:
    return {d["code"]: d for d in load("products/documents_plain.json")["items"]}


def supplements() -> dict[str, dict]:
    return {d["code"]: d for d in load("products/supplements.json")["items"]}


def short_debt(cid: str) -> tuple[int, int]:
    """(本行短借, 他行短借)。舊專案的放款檔沒有帶過來，本行短借＝財報短期借款－聯徵他行短借。"""
    other = sum(int(o["balance"]) for o in jcic(cid)["other_bank_loans"] if o["short_term"])
    return max(0, int(financials(cid)[-1]["short_term_debt"]) - other), other
