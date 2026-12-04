"""模組登記表與第一句話分派（指引 6.2）。加新模組：在 MODULES 加一筆、在 modules/<id>/ 放程式。"""
from __future__ import annotations

import re

MODULES = [
    {"id": "sme-loan", "name": "企業貸款", "audience": "企業", "roles": ["customer"], "status": "active",
     "keywords": r"借|貸|資金|週轉|周轉|缺錢|缺.{0,6}萬|買.{0,4}料|備料|進貨|設備|機器|廠房|發薪|薪水|訂單|大單|創業|融資|信保|太陽能|節能"},
]
# 明確屬於別的業務（現在沒有模組）
OTHER = r"信用卡|基金|股票|理財|投資|房貸|車貸|信貸|開戶|匯款|轉帳|外匯|換匯|保險|定存利率|存款利率"


def active() -> list[dict]:
    return [m for m in MODULES if m["status"] == "active"]


def dispatch(text: str) -> tuple[str | None, bool]:
    """(模組 id, 是否明確是別的業務)。"""
    for m in active():
        if re.search(m["keywords"], text) and not re.search(OTHER, text):
            return m["id"], False
    return None, bool(re.search(OTHER, text))


def offer() -> str:
    return "目前可以幫你辦" + "、".join(m["name"] for m in active())
