"""流程 C2：法規異動通報單（F-116，鐵律 20）。`requires_confirmation=True`，**只有法遵主管（或管理員）能按確認**
（/api/actions 由 `api_compliance.check_action_role` 先擋 403，handler 也再檢查）。
確認後：建立通報單 RN-<法規>-<序號>，每個負責單位一筆待辦，期限＝資料日 as_of＋policy_compliance.json 的 amend_days
（工程預設 30 天）；寫稽核紀錄。未確認前沒有待辦。"""
from __future__ import annotations

import datetime as dt

from ..bank.store import BankError
from . import _compliance_common as cc
from .registry import Tool, ToolContext

DEFAULT_AMEND_DAYS = 30


def due_date() -> str:
    days = int((cc.cp_store().policy or {}).get("amend_days") or DEFAULT_AMEND_DAYS)
    return (dt.date.fromisoformat(cc.as_of()) + dt.timedelta(days=days)).isoformat()


def plan(reg) -> list[dict]:
    """負責單位 → 要處理的義務（部分涵蓋、未涵蓋）。"""
    groups: dict[str, list[str]] = {}
    for o in reg.obligations:
        if o.coverage in ("partial", "missing"):
            groups.setdefault(o.owner_dept or "法令遵循處", []).append(o.ob_id)
    due = due_date()
    return [{"dept": d, "due": due, "ob_ids": ids} for d, ids in groups.items()]


def _gate(ctx):
    reg = cc.reg_of(ctx)
    if reg.status == "noticed":
        raise BankError(f"{reg.reg_id} 已發出通報單")
    if not reg.obligations or any(o.coverage is None for o in reg.obligations):
        raise BankError("還沒完成衝擊分析（每條義務都要有涵蓋狀態），不能產生通報單")
    items = plan(reg)
    if not items:
        raise BankError("所有義務都已涵蓋，不需要通報負責單位修訂內規")
    return reg, items


def describe_action(args: dict, ctx: ToolContext) -> dict:
    reg, items = _gate(ctx)
    s = reg.public()["coverage_stats"]
    fields = [
        {"label": "法規", "value": f"{reg.reg_id}（{reg.source}）{reg.title}"},
        {"label": "義務", "value": f"{len(reg.obligations)} 條：已涵蓋 {s['covered']}、部分 {s['partial']}、未涵蓋 {s['missing']}"},
        {"label": "負責單位與期限", "value": "；".join(f"{i['dept']} {len(i['ob_ids'])} 項（{i['due']} 前）" for i in items)},
        {"label": "受影響商品", "value": "、".join(p["name"] for p in reg.affected_products) or "沒有"},
        {"label": "確認後", "value": "發出法規異動通報單，各負責單位多一筆待辦；只有法遵主管能按確認"},
    ]
    return {"title": "發出法規異動通報單", "fields": fields, "notice": "本通報單由 AI 輔助產生，經法令遵循人員審閱"}


def handler(args: dict, ctx: ToolContext) -> dict:
    name, uid = cc.require_sign_role(ctx, "發出法規異動通報單")
    reg, items = _gate(ctx)
    from ..compliance.types import Notice
    from ..wealth import audit
    store = cc.cp_store()
    seq = sum(1 for n in store.notices if n.reg_id == reg.reg_id) + 1
    officer = getattr(getattr(ctx, "session", None), "cp_officer", "")  # 按「產生通報單」的法遵承辦（api_compliance 設）
    notice = Notice(notice_id=f"RN-{reg.reg_id.replace('-', '')}-{seq:02d}", reg_id=reg.reg_id, title=reg.title,
                    created_at=audit.now_text(), officer=officer, signed_by=name or "法遵主管", items=items)
    store.add_notice(notice)
    reg.status = "noticed"
    audit.append(notice.signed_by, "create_notice", reg.reg_id,
                 {"notice_id": notice.notice_id, "items": [{"dept": i["dept"], "due": i["due"], "count": len(i["ob_ids"])} for i in items]},
                 actor_id=uid)
    return {"status": "noticed", "notice": notice.public(),
            "_events": [cc.reg_event(reg, "coverage_updated"), {"type": "notice_created", "notice": notice.public()}]}


def summarize(r: dict) -> str:
    n = r["notice"]
    return f"已發出 {n['notice_id']}：" + "、".join(f"{i['dept']}（{i['due']} 前）" for i in n["items"])


TOOL = Tool(
    name="create_notice",
    description="產生並發出法規異動通報單（會跳確認卡，只有法遵主管能按確認）：摘要、差異表、修訂建議、負責單位與期限。"
                "只在法遵人員按「產生通報單」或明確要求時呼叫。",
    input_schema={"type": "object", "properties": {}},
    requires_confirmation=True, handler=handler, describe_action=describe_action, summarize=summarize,
)
