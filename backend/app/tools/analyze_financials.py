"""流程 A：財務分析（F-55）。3 年的流動、速動、負債比、利息保障倍數、成長、毛利率、淨利率、DSO、DIO、DPO、營運週轉天數；全部程式算。"""
from __future__ import annotations

from ..credit import workbench as cw
from .registry import Tool, ToolContext


def handler(args: dict, ctx: ToolContext) -> dict:
    from ..credit.financials import analyze_financials
    store, case, _ = cw.case_info(ctx)
    result = analyze_financials(store, case["case_id"])
    return cw.record(ctx, "analyze_financials", result, section_data={"c4_financials": result}) if ctx.session is not None else result


def summarize(r: dict) -> str:
    y = (r.get("years") or [{}])[-1]
    return (f"{y.get('year')}：流動比率 {y.get('current_ratio')}、負債比 {y.get('debt_ratio')}、DSO {y.get('dso')} 天、"
            f"營運週轉 {y.get('cycle_days')} 天；提醒 {len(r.get('flags', []))} 項")


TOOL = Tool(
    name="analyze_financials",
    description="分析借戶近 3 年財報：流動比率、速動比率、負債比、利息保障倍數、營收成長、毛利率、淨利率、DSO、DIO、DPO、營運週轉天數、營運資金，並跟示範門檻比較。數字全部由程式算。",
    input_schema={"type": "object", "properties": {}},
    requires_confirmation=False, handler=handler, summarize=summarize,
)
