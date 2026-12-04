"""流程 A：三流交叉驗證（F-57，README 13.5.3）。財報營收、401 銷項、本行入帳互相比對；每個疑點有代號、嚴重度、數字證據。
不下結論，由 RM 查證。疑點表存進報告第 6 段（recorded_findings），R-C03 比對有沒有被改（鐵律 15）。"""
from __future__ import annotations

import copy

from ..credit import workbench as cw
from .registry import Tool, ToolContext


def handler(args: dict, ctx: ToolContext) -> dict:
    from ..credit.crossval import cross_validate
    store, case, _ = cw.case_info(ctx)
    result = cross_validate(store, case["case_id"])
    if ctx.session is None:
        return result
    r = cw.report(ctx)
    r.recorded_findings = copy.deepcopy(result.get("findings", []))
    return cw.record(ctx, "cross_validate", result, section_data={"c6_findings": result})


def summarize(r: dict) -> str:
    f = r.get("findings", [])
    if not f:
        return "三流一致，沒有疑點"
    return "疑點：" + "、".join(f"{x['finding_id']}（{x['severity']}）" for x in f)


TOOL = Tool(
    name="cross_validate",
    description="三流交叉驗證：比對財報營收、401 營業稅銷項、本行入帳（同期間），以及應收帳款成長、毛利率突變、存貨暴增、存款驟降。回傳疑點代號 X-01～X-07、嚴重度、比對的兩個數字與差異、可能原因。疑點一定要寫進報告第 6 段，不能淡化或自己編理由。",
    input_schema={"type": "object", "properties": {}},
    requires_confirmation=False, handler=handler, summarize=summarize,
)
