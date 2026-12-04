"""財管建議書（流程 B）的計算與合規引擎：純 Python、只用標準函式庫。

這個套件不 import LLM 閘道或任何模型 SDK（T-HN-027）：數字一律由這裡的函式算，
合規檢查也是純程式判斷，模型只負責撰寫文字。介面見 docs/plan-wealth-proposal.md 第 4、5 節。
"""
from .store import WealthError, WealthStore, get_wealth_store

__all__ = ["WealthError", "WealthStore", "get_wealth_store"]
