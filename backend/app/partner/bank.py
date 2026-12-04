"""銀行端介面。現在沒有接真的銀行端：BANK_MODE=auto（預設）逐站自動通過。
之後和朋友的專案整合：BANK_MODE=external＋BANK_TOKEN，由對方 POST /api/partner/bank/events 推進節點、GET /api/partner/bank/case 取送件包。
（本 repo 掛在 /api/partner/bank/*。）"""
from __future__ import annotations

from .config import env


def mode() -> str:
    return env("BANK_MODE", "auto").lower()


def token() -> str:
    return env("BANK_TOKEN")


def passed(node: dict, elapsed: float) -> bool:
    """這個銀行端節點過了沒。"""
    if mode() == "external":
        return node.get("bank_status") == "done"
    return elapsed >= node["seconds"]
