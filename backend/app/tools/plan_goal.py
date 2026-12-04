"""流程 B：目標試算（F-21）。確定性公式（終值／年金），假設報酬標在結果裡；method=monte_carlo 另跑歷史重抽樣（F-29）。"""
from __future__ import annotations

from ..wealth import workbench as wb
from .registry import Tool, ToolContext

FIELDS = ("goal_type", "target_amount", "years", "current_amount", "monthly_contribution", "assumed_return",
          "monthly_withdrawal")


def handler(args: dict, ctx: ToolContext) -> dict:
    from ..bank.store import BankError
    from ..wealth.planning import plan_goal
    store, _, _ = wb.client_info(ctx)
    result = plan_goal(**{k: args[k] for k in FIELDS if k in args})
    if args.get("method") == "monte_carlo":  # F-29：用方案的歷史組合報酬重抽樣
        from ..wealth.montecarlo import monte_carlo_goal
        p = wb.proposal(ctx, create=False)
        plan_id = args.get("plan_id") or (p.recommended_plan_id if p else "")
        plan = p.plans.get(plan_id) if p else None
        if not plan:
            raise BankError("蒙地卡羅要用已建立的配置方案：請先 build_allocation，或指定 plan_id")
        weights = {i["product_id"]: i["weight"] for i in plan.get("items", []) if i.get("weight")}
        mc = monte_carlo_goal(store, weights, args.get("years", 0), args.get("current_amount", 0),
                              args.get("monthly_contribution", 0), args.get("monthly_withdrawal", 0),
                              args.get("target_amount", 0))
        mc["plan_id"] = plan_id
        result["monte_carlo"] = mc
    return wb.record(ctx, "plan_goal", result, section_data={"s3_goal": result})


def summarize(result: dict) -> str:
    mc = result.get("monte_carlo")
    if mc:
        prob = mc.get("success_probability")
        return (f"蒙地卡羅 {mc['runs']} 次（{mc['plan_id']}）："
                + (f"成功機率 {prob * 100:.1f}%、" if prob is not None else "")
                + f"期末中位數 NT${mc['end_value_p50']:,}")
    if "years_sustainable" in result:
        return f"可支應約 {result['years_sustainable']} 年" if result.get("years_sustainable") is not None else "可以長期支應"
    if result.get("gap") is not None:
        return f"缺口 NT${result['gap']:,.0f}"
    return f"預估終值 NT${result.get('projected_value', 0):,.0f}"


TOOL = Tool(
    name="plan_goal",
    description="目標試算（可加 method=monte_carlo 算成功機率）：給目標金額、年限、現有資金、每月投入、假設年報酬，算缺口、需要的每月投入、需要的年報酬；退休提領型（retirement_income）給每月提領金額，算可以撐幾年。",
    input_schema={"type": "object", "properties": {
        "goal_type": {"type": "string", "enum": ["retirement_income", "education", "growth", "regular_saving"]},
        "target_amount": {"type": "number", "description": "目標金額（新臺幣）"},
        "years": {"type": "number", "description": "年限"},
        "current_amount": {"type": "number", "description": "現有可投入資金"},
        "monthly_contribution": {"type": "number"},
        "assumed_return": {"type": "number", "description": "假設年報酬，小數（0.04 = 4%）"},
        "monthly_withdrawal": {"type": "number", "description": "退休每月提領金額"},
        "method": {"type": "string", "enum": ["deterministic", "monte_carlo"],
                   "description": "deterministic＝固定報酬公式（預設）；monte_carlo＝用方案的歷史月報酬重抽樣 1,000 次，算成功機率與 10／50／90 百分位"},
        "plan_id": {"type": "string", "description": "monte_carlo 用哪個方案（預設建議方案）"},
    }, "required": ["goal_type", "years", "assumed_return"]},
    requires_confirmation=False, handler=handler, summarize=summarize,
)
