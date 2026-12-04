"""流程 B：壓力測試（F-22）：歷史與假設情境，「投入 100 萬最壞時剩多少」。"""
from __future__ import annotations

from ..bank.store import BankError
from ..wealth import workbench as wb
from .registry import Tool, ToolContext


def handler(args: dict, ctx: ToolContext) -> dict:
    from ..wealth.stress import run_stress_test
    store, _, _ = wb.client_info(ctx)
    p = wb.proposal(ctx)
    plan = p.plans.get(args.get("plan_id") or p.recommended_plan_id)
    if plan is None:
        raise BankError(f"沒有這個方案：{args.get('plan_id')}（先用 build_allocation 建方案）")
    weights = {i["product_id"]: i["weight"] for i in plan["items"]}
    result = run_stress_test(store, weights, amount=1_000_000)
    result["plan_id"] = plan["plan_id"]
    plan["stress"] = result
    return wb.record(ctx, "run_stress_test", result, section_data={"s6_stress": result})


TOOL = Tool(
    name="run_stress_test",
    description="對一個方案做壓力測試（歷史：2015 新興急跌、2020 股災、2022 股債雙殺；假設：股市 −30%、利率急升、台幣升值 10%），回傳投入 100 萬時各情境最壞剩多少、跌幅、回到原點月數。",
    input_schema={"type": "object", "properties": {"plan_id": {"type": "string", "description": "沒填 = 建議方案"}}},
    requires_confirmation=False, handler=handler,
)
