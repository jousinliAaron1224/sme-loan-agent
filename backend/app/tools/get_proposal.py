"""流程 B：讀目前的建議書摘要（F-29）。唯讀；後續對話（客戶版摘要、依意見修改）用它取得建議方案與數字。"""
from __future__ import annotations

from ..bank.store import BankError
from ..wealth import workbench as wb
from .registry import Tool, ToolContext

ITEM_KEYS = ("product_id", "name", "weight", "amount_twd", "rr", "asset_class", "region", "currency", "action")


def handler(args: dict, ctx: ToolContext) -> dict:
    p = wb.proposal(ctx, create=False)
    if p is None:
        raise BankError("這位客戶還沒有建議書；請先做建議書")
    plan = p.plans.get(p.recommended_plan_id) or {}
    stress = plan.get("stress") or {}
    worst = None
    for sc in stress.get("scenarios", []) or []:
        if worst is None or sc.get("worst_value", 0) < worst["worst_value"]:
            worst = {"name": sc.get("name"), "worst_value": sc.get("worst_value"), "amount": sc.get("amount")}
    check = p.latest_check or {}
    profile = p.sections["s1_profile"].data or {}
    goal = p.sections["s3_goal"].data or {}
    prr = plan.get("prr")
    result = {
        "proposal_id": p.proposal_id, "status": p.status, "client_name": p.client_name,
        "risk_profile": (profile.get("kyc") or {}).get("risk_profile") or profile.get("risk_profile"),
        "age": profile.get("age"), "is_elderly": profile.get("is_elderly"),
        "horizon_years": (profile.get("kyc") or {}).get("horizon_years") or profile.get("horizon_years"),
        "recommended_plan": {
            "plan_id": p.recommended_plan_id, "name": plan.get("name"),
            "prr": prr.get("prr") if isinstance(prr, dict) else prr,
            "items": [{k: i.get(k) for k in ITEM_KEYS} for i in plan.get("items", [])],
            "metrics": plan.get("metrics"),
        },
        "other_plans": [{"plan_id": k, "name": v.get("name")} for k, v in p.plans.items() if k != p.recommended_plan_id],
        "goal": {k: goal.get(k) for k in ("goal_type", "monthly_withdrawal", "years_sustainable", "gap",
                                         "projected_value", "required_monthly_contribution") if goal.get(k) is not None},
        "monte_carlo": goal.get("monte_carlo"),
        "stress_worst": worst,
        "latest_check": {"round": check.get("round"), "block_count": check.get("block_count"),
                         "blocks": check.get("blocks", []), "warns": check.get("warns", [])},
        "review": p.review,
    }
    return wb.record(ctx, "get_proposal", result)


def summarize(r: dict) -> str:
    plan = r["recommended_plan"]
    return f"{r['proposal_id']}（{r['status']}）建議方案 {plan['plan_id']}，PRR {plan['prr']}"


TOOL = Tool(
    name="get_proposal",
    description="讀這位客戶目前建議書的摘要：建議方案（商品、比例、金額、PRR、歷史指標）、目標試算、蒙地卡羅、壓力測試最差情境、最新合規檢查、主管覆核意見。寫客戶版摘要、面談重點或依意見修改前先讀。",
    input_schema={"type": "object", "properties": {}},
    requires_confirmation=False, handler=handler, summarize=summarize,
)
