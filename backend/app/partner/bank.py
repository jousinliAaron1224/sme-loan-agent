"""銀行端介面。現在沒有接真的銀行端：BANK_MODE=auto（預設）逐站自動通過。
之後和朋友的專案整合：BANK_MODE=external＋BANK_TOKEN，由對方 POST /api/partner/bank/events 推進節點、GET /api/partner/bank/case 取送件包。
（本 repo 掛在 /api/partner/bank/*。）
後台模式：BANK_MODE=intake（或行員在後台 PUT /api/intake/mode 切換）→ 銀行端節點等行員在 /api/intake/cases/{id}/advance 推進
（送件時 app/intake/hook.py 建案件，並在節點記 intake_case）。auto 模式下後台也能提前推進，節點自動通過時同步回後台。"""
from __future__ import annotations

from .config import env


def mode() -> str:
    from ..intake import store as intake
    return intake.mode_override() or env("BANK_MODE", "auto").lower()


def token() -> str:
    return env("BANK_TOKEN")


def passed(node: dict, elapsed: float) -> bool:
    """這個銀行端節點過了沒。"""
    from ..intake import store as intake
    m = mode()
    if m == "external":
        if node.get("bank_status") == "done":
            intake.sync(node)
            return True
        return False
    done = intake.passed(node)
    if m == "intake" and done is not None:
        return done
    if done or elapsed >= node["seconds"]:
        intake.sync(node)
        return True
    return False
