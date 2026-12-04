"""模組對照表：共用 API 與 Agent 迴圈依 state["module"] 找到模組。新增模組在 HANDLERS 加一行。

每個 handler 提供：ID、SLOTS、tools（工具模組：TOOLS、run、snapshot）、begin、tick、facts、steps、panels、decorate、event、
situation、book_callback、company、first_question。
"""
from __future__ import annotations

from .. import state
from .biz_account import handler as biz_account
from .payroll import handler as payroll
from .trade_lc import handler as trade_lc
from .sme_loan import handler as sme_loan

HANDLERS = {"sme-loan": sme_loan, "biz-account": biz_account, "payroll": payroll, "trade-lc": trade_lc}
DEFAULT = "sme-loan"  # 還沒分派到模組時（首頁）用企業貸款的畫面資料


def get(module_id: str | None = None):
    return HANDLERS.get(module_id or state.get()["module"] or DEFAULT, HANDLERS[DEFAULT])


def new_conversation(confirm: bool) -> None:
    """開啟新對話（各模組共用）：確認後清空本次對話與暫存，回到首頁開場。"""
    from .sme_loan import service
    service.new_conversation(confirm)
