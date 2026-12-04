"""流程 D：派發名單給理專（F-140）。主管已核准且法遵已核決（同意或修改後同意）才能派發；只有行銷主管能確認。
依名單（R-MK09 之後的本波）每位客戶原本的理專建「行銷任務」（marketing/store.dispatch）。
**不發送任何簡訊、LINE、Email**（鐵律 24）。"""
from __future__ import annotations

from ..auth.roles import MARKETING_APPROVE_ROLES
from ..bank.store import BankError
from . import marketing_workbench as mw
from .registry import Tool, ToolContext


def _gate(ctx: ToolContext):
    camp, _ = mw.campaign_of(ctx)
    mw.sync_compliance(camp)
    problems = mw.ms().dispatch_blockers(camp.campaign_id)
    if problems:
        raise BankError("不能派發：" + "；".join(problems))
    return camp


def describe_action(args: dict, ctx: ToolContext) -> dict:
    camp = _gate(ctx)
    names = {a.get("advisor_id"): a.get("name", a.get("advisor_id")) for a in mw.ms().advisors()}
    f = camp.funnel
    per = "、".join(f"{names.get(a, a)} {n}" for a, n in sorted(f.by_advisor.items()))
    return {"title": "派發名單給理專", "fields": [
        {"label": "活動", "value": f"{camp.campaign_id} {camp.title}"},
        {"label": "派發人數", "value": f"{f.final} 位"},
        {"label": "各理專", "value": per or "—"},
        {"label": "排到下一波", "value": f"{len(f.queued)} 位（每位理專上限 {mw.policy().get('max_leads_per_advisor', 40)}）"},
        {"label": "法遵", "value": mw.compliance_text(camp)},
        {"label": "主管核准", "value": f"{camp.approval.get('by', '')} {camp.approval.get('at', '')}".strip()},
        {"label": "注意", "value": "系統不會發送任何簡訊、LINE、Email；由理專依名單聯繫"},
    ]}


def handler(args: dict, ctx: ToolContext) -> dict:
    if mw.actor_role(ctx) not in MARKETING_APPROVE_ROLES:
        raise BankError("派發名單需要「行銷主管」角色")
    camp = _gate(ctx)
    from ..auth.deps import actor_of
    from ..wealth import audit
    name, uid = actor_of(getattr(ctx.session, "actor", None), "行銷主管")
    camp = mw.call(mw.ms().dispatch, camp.campaign_id, name)
    d = camp.dispatch
    audit.append(name, "dispatch_leads", camp.campaign_id, {"task_count": d["task_count"], "by_advisor": d["by_advisor"]},
                 actor_id=uid)
    return {"status": "dispatched", "task_count": d["task_count"], "by_advisor": d["by_advisor"], "queued": d["queued"]}


def summarize(r: dict) -> str:
    return f"已派發 {r['task_count']} 位（" + "、".join(f"{a} {n}" for a, n in sorted(r["by_advisor"].items())) + "）"


TOOL = Tool(
    name="dispatch_leads",
    description="把最終名單派發給各理專成為「行銷任務」（會跳確認卡，只有行銷主管能按確認）。主管已核准、法遵已核決（同意或修改後同意）才能派發。不會發送任何訊息給客戶。只在使用者明確說要派發時呼叫。",
    input_schema={"type": "object", "properties": {}},
    requires_confirmation=True, handler=handler, describe_action=describe_action, summarize=summarize,
)
