"""薪資轉帳與企業貸款的「發薪」關鍵字衝突：句中有薪轉關鍵字、且沒有借貸字眼時才分派到薪資轉帳。"""
from __future__ import annotations

import re

KEYWORDS = r"薪轉|薪資轉帳|代發|發薪|撥薪|員工薪資|薪資帳戶"
LOAN = r"借|貸|融資|缺"


def wants_payroll(text: str) -> bool:
    return bool(re.search(KEYWORDS, text)) and not re.search(LOAN, text)
