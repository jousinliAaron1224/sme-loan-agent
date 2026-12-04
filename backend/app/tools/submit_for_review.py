"""流程 B：送出主管覆核（F-25）。需要理專確認（架構鐵律 3、10）；最新合規檢查有 BLOCK 或 WARN 沒說明時拒絕（架構鐵律 9）。"""
from __future__ import annotations

from ..bank.store import BankError
from ..wealth import workbench as wb
from .registry import Tool, ToolContext


def _gate(ctx: ToolContext):
    p = wb.proposal(ctx, create=False)
    if p is None:
        raise BankError("還沒有建議書")
    problems = p.submit_problems()
    if problems:
        raise BankError("不能送出：" + "；".join(problems))
    return p


def describe_action(args: dict, ctx: ToolContext) -> dict:
    p = _gate(ctx)
    plan = p.plans[p.recommended_plan_id]
    prr = plan.get("prr")
    prr = prr.get("prr") if isinstance(prr, dict) else prr
    check = p.latest_check
    warns = [r for r in check["results"] if r.get("status") == "fail" and r.get("severity") == "WARN"]
    fields = [
        {"label": "客戶", "value": p.client_name},
        {"label": "文件編號", "value": p.proposal_id},
        {"label": "建議方案", "value": f"{plan['plan_id']}「{plan.get('name', '')}」"},
        {"label": "組合風險等級 PRR", "value": str(prr)},
        {"label": "合規檢查", "value": f"第 {check['round']} 次：BLOCK 0、WARN {len(warns)}"},
    ] + [{"label": r["rule_id"], "value": r.get("message", "")} for r in warns] + [
        {"label": "送出後", "value": "狀態改為「待主管覆核」並鎖定，不能再修改"}]
    return {"title": "送出主管覆核", "fields": fields}


def handler(args: dict, ctx: ToolContext) -> dict:
    p = _gate(ctx)
    from ..wealth import audit
    from ..auth.deps import actor_of
    name, uid = actor_of(getattr(ctx.session, "actor", None), wb.ADVISOR_NAME)  # F-94
    p.status = "pending_review"
    p.review = {"submitted_by": name, "note": args.get("note", ""),
                "submitted_at": audit.now_text()}
    audit.append(name, "submit", p.proposal_id,
                 {"plan_id": p.recommended_plan_id, "check_round": (p.latest_check or {}).get("round")}, actor_id=uid)
    return {"status": "submitted", "proposal_id": p.proposal_id, "proposal_status": p.status,
            "_events": [wb.updated_event(p, ["cover"])]}


TOOL = Tool(
    name="submit_for_review",
    description="把建議書送給主管覆核（會跳確認卡，理專按確認才送出）。只有在最新一次合規檢查沒有 BLOCK、每個 WARN 都已說明時才能送出。送出後建議書鎖定。只在理專明確說要送出時呼叫。",
    input_schema={"type": "object", "properties": {"note": {"type": "string", "description": "給主管的備註"}}},
    requires_confirmation=True, handler=handler, describe_action=describe_action,
)
