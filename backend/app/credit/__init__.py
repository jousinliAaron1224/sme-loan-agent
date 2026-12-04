"""授信報告 Agent（流程 A）的資料、計算與合規引擎：純 Python、只用標準函式庫。

這個套件不 import LLM 閘道或任何模型 SDK（T-HN-056）：數字一律由這裡的函式算，
合規檢查也是純程式判斷，模型只負責撰寫文字。介面見 docs/plan-credit-memo.md 第 3、4 節。
（report.py、workbench.py 由主對話實作。）
"""
from .store import CreditError, CreditStore, get_credit_store

__all__ = ["CreditError", "CreditStore", "get_credit_store"]
