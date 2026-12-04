"""流程 D：企劃送主管核准（F-139）。確認卡只有行銷主管（或管理員）能按確認（handler 檢查登入角色；
API 的確認另外先回 403，見 api_marketing.check_action_role）。"""
from __future__ import annotations

from ..auth.roles import MARKETING_APPROVE_ROLES
from ..bank.store import BankError
from . import marketing_workbench as mw
from .registry import Tool, ToolContext


def _gate(ctx: ToolContext):
    camp, _ = mw.campaign_of(ctx)
    mw.require_editable(camp)
    problems = []
    if camp.funnel is None or not camp.funnel.final:
        problems.append("還沒有最終名單")
    if camp.estimate is None:
        problems.append("還沒有成效預估")
    if not mw.copies_ready(camp):
        problems.append("文案還沒全部通過預檢")
    if ((camp.compliance or {}).get("status") or "none") == "none":
        problems.append("文案還沒送法遵檢核")
    if (camp.approval or {}).get("status") == "approved":
        problems.append("主管已經核准過")
    if problems:
        raise BankError("不能送主管核准：" + "；".join(problems))
    return camp


def describe_action(args: dict, ctx: ToolContext) -> dict:
    camp = _gate(ctx)
    est = camp.estimate
    camp.approval = {**(camp.approval or {}), "status": "pending"}
    return {"title": "送行銷主管核准企劃", "fields": [
        {"label": "活動", "value": f"{camp.campaign_id} {camp.title}"},
        {"label": "名單人數", "value": f"{camp.funnel.final:,} 位"},
        {"label": "預算", "value": f"NT${int(camp.budget or 0):,}"},
        {"label": "預估成本", "value": f"NT${int(est.cost):,}"},
        {"label": "預估回應／轉換", "value": f"{est.responses} 位／{est.conversions} 位"},
        {"label": "預估投報", "value": "—" if est.roi is None else f"{est.roi:.2f}"},
        {"label": "法遵狀態", "value": mw.compliance_text(camp)},
        {"label": "誰確認", "value": "只有行銷主管能按確認"},
    ]}


def handler(args: dict, ctx: ToolContext) -> dict:
    if mw.actor_role(ctx) not in MARKETING_APPROVE_ROLES:
        raise BankError("核准企劃需要「行銷主管」角色")
    camp = _gate(ctx)
    from ..auth.deps import actor_of
    from ..wealth import audit
    name, uid = actor_of(getattr(ctx.session, "actor", None), "行銷主管")
    camp.approval = {"status": "approved", "by": name, "at": audit.now_text(), "comment": args.get("note", "")}
    if camp.status in ("planning", "compliance"):
        camp.status = "approval"
    audit.append(name, "approve_plan", camp.campaign_id, {"final": camp.funnel.final}, actor_id=uid)
    return {"status": "approved", "approved_by": name, "compliance": mw.compliance_text(camp)}


def summarize(r: dict) -> str:
    return f"行銷主管 {r['approved_by']} 已核准企劃"


TOOL = Tool(
    name="submit_plan_for_approval",
    description="把企劃送行銷主管核准（會跳確認卡，只有行銷主管能按確認）。要有名單、預估、文案全部通過預檢且已送法遵。只在使用者明確說要送主管核准時呼叫。",
    input_schema={"type": "object", "properties": {"note": {"type": "string", "description": "給主管的備註"}}},
    requires_confirmation=True, handler=handler, describe_action=describe_action, summarize=summarize,
)
