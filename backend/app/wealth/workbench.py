"""流程 B 工具的共用部分：取得財管資料、session 裡的建議書、產生串流事件。

工具結果可以帶 `_events`（事件清單），Agent 迴圈會把它拿掉、另外送給前端（`proposal_updated`、`compliance_result`），
所以模型看不到這些事件，只看到工具結果本身。
"""
from __future__ import annotations

import copy
import datetime as dt
from typing import Any

from ..bank.store import BankError
from .proposal import Proposal

ADVISOR_NAME = "周理專（虛構）"


def wealth_store():
    from .store import get_wealth_store
    return get_wealth_store()


def age_of(birth_date: str, as_of: str) -> int:
    b, a = dt.date.fromisoformat(birth_date), dt.date.fromisoformat(as_of)
    return a.year - b.year - ((a.month, a.day) < (b.month, b.day))


def client_info(ctx) -> tuple[Any, dict, int]:
    store = wealth_store()
    try:
        client = store.client(ctx.customer_id)
    except Exception as exc:
        raise BankError(str(exc)) from exc
    return store, client, age_of(client["birth_date"], str(store.as_of))


def kyc_expired(client: dict, as_of: str) -> bool:
    return str(client["kyc"]["expires_on"]) < as_of


def proposal(ctx, create: bool = True) -> Proposal | None:
    session = ctx.session
    if session is None:
        return None
    if session.proposal is None and create:
        store, client, _ = client_info(ctx)
        if kyc_expired(client, str(store.as_of)):
            raise BankError("客戶 KYC 已過期，依規定不能產出建議書；請先安排客戶重做 KYC（不能引導客戶作答）")
        session.proposal = Proposal.new(ctx.customer_id, client["name"], ADVISOR_NAME, str(store.as_of))
    return session.proposal


def require_editable(p: Proposal) -> None:
    if p.locked:
        raise BankError(f"建議書已送出（{p.status}），已鎖定不能修改")


def updated_event(p: Proposal, changed: list[str]) -> dict:
    p.refresh_generated(wealth_store())
    # 深拷貝：建議書裡存的是工具結果本身，事件又掛在工具結果上，不拷貝會互相參照（JSON 無法序列化）
    snapshot = copy.deepcopy(p.public())
    for plan in snapshot.get("plans", {}).values():
        plan.pop("_events", None)
    return {"type": "proposal_updated", "proposal_id": p.proposal_id, "changed": changed, "proposal": snapshot}


def record(ctx, tool: str, result: dict, changed: list[str] | None = None, section_data: dict | None = None) -> dict:
    """把工具結果的數字收進建議書（R-W14 用），必要時更新段落資料，並附上 proposal_updated 事件。"""
    p = proposal(ctx, create=True)
    if p is None:
        return result
    p.add_facts(tool, result)
    for sid, data in (section_data or {}).items():
        p.sections[sid].data = data
    result["_events"] = [updated_event(p, changed or list(section_data or {}))]
    return result
