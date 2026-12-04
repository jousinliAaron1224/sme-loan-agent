"""模組登記表與第一句話分派（指引 6.2）。加新模組：在 MODULES 加一筆、在 modules/<id>/ 放程式。"""
from __future__ import annotations

import re

MODULES = [
    {"id": "sme-loan", "name": "企業貸款", "audience": "企業", "roles": ["customer"], "status": "active",
     "steps": [("basic", "申貸基本資料"), ("plans", "推薦方案"), ("terms", "金額與期間"), ("docs", "應備文件"), ("health", "送件前體檢"), ("submit", "送出申請")],
     "keywords": r"^其他：|借|貸|購料|薪資|備貨|資金|週轉|周轉|缺錢|缺.{0,6}萬|買.{0,4}料|備料|進貨|設備|機器|廠房|發薪|薪水|訂單|大單|創業|融資|信保|太陽能|節能"},
    # Chris 範圍（docs/指引_20261204_企業開戶與企業主理財.md、docs/指引_20261204_進出口開狀與薪轉代發.md）；planned＝還不會被分派到
    {"id": "biz-account", "name": "企業開戶", "audience": "企業", "roles": ["customer"], "status": "active",
     "steps": [("company", "公司基本資料"), ("ubo", "實質受益人辨識"), ("purpose", "開戶目的與往來"),
               ("docs", "應備文件"), ("setup", "帳戶與服務設定"), ("book", "預約臨櫃面簽")],
     "keywords": r"開戶|公司戶|法人戶|存款帳戶|企業帳戶|公司帳戶|行號帳戶|網路銀行|企業網銀"},
    {"id": "trade-lc", "name": "進口開狀", "audience": "企業", "roles": ["customer"], "status": "planned",
     "steps": [("deal", "交易基本資料"), ("import", "輸入規定檢核"), ("terms", "信用狀條件"),
               ("docs", "應提示單據"), ("limit", "額度與保證金"), ("submit", "申請書確認")],
     "keywords": r"信用狀|開狀|L/?C|進口|出口|國外供應商|貿易條件|FOB|CIF|押匯"},
    {"id": "payroll", "name": "薪資轉帳", "audience": "企業", "roles": ["customer"], "status": "active",
     "steps": [("account", "撥薪帳戶與條件"), ("roster", "員工名單"), ("check", "名單檢核"),
               ("onboard", "員工開戶安排"), ("contract", "約定書與權限"), ("file", "首次撥薪檔")],
     "keywords": r"薪轉|薪資轉帳|代發|發薪|撥薪|員工薪資|薪資帳戶"},
]
# 明確屬於別的業務（現在沒有模組）
OTHER = r"信用卡|基金|股票|理財|投資|房貸|車貸|信貸|匯款|轉帳|外匯|換匯|保險|定存利率|存款利率"


def active() -> list[dict]:
    return [m for m in MODULES if m["status"] == "active"]


def dispatch(text: str) -> tuple[str | None, bool]:
    """(模組 id, 是否明確是別的業務)。"""
    from .payroll.dispatch import wants_payroll
    if wants_payroll(text) and any(m["id"] == "payroll" for m in active()):  # 和企業貸款的「發薪」衝突時的判斷（payroll/dispatch.py）
        return "payroll", False
    for m in active():
        if re.search(m["keywords"], text) and not re.search(OTHER, text):
            return m["id"], False
    return None, bool(re.search(OTHER, text))


def steps(module_id: str) -> list[tuple[str, str]]:
    """工作頁步驟（由上而下）；每個模組自己定義。"""
    return next(m["steps"] for m in MODULES if m["id"] == module_id)


def offer() -> str:
    return "目前提供之服務：" + "、".join(m["name"] for m in active())
