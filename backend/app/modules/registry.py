"""模組登記表與第一句話分派（指引 6.2）。加新模組：在 MODULES 加一筆、在 modules/<id>/ 放程式。"""
from __future__ import annotations

import re

MODULES = [
    {"id": "sme-loan", "name": "企業貸款", "audience": "企業", "roles": ["customer"], "status": "active",
     "steps": [("basic", "申貸基本資料"), ("plans", "適合的方案"), ("terms", "金額與期數"), ("docs", "應備文件"), ("health", "送件前體檢"), ("submit", "送出申請")],
     "keywords": r"借|貸|購料|薪資|備貨|資金|週轉|周轉|缺錢|缺.{0,6}萬|買.{0,4}料|備料|進貨|設備|機器|廠房|發薪|薪水|訂單|大單|創業|融資|信保|太陽能|節能"},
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


def steps(module_id: str) -> list[tuple[str, str]]:
    """工作頁步驟（由上而下）；每個模組自己定義。"""
    return next(m["steps"] for m in MODULES if m["id"] == module_id)


def offer() -> str:
    return "目前提供之服務：" + "、".join(m["name"] for m in active())
