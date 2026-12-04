"""流程 A：外部資料（模擬，F-58）。模擬聯徵（他行借款、逾期、退票、拒絕往來、被查詢次數）、公司登記異動、訴訟、裁罰、負面新聞。
拒絕往來時結果帶 stop（R-C10）。全部標「模擬資料」；只用於本案（鐵律 16）。"""
from __future__ import annotations

from ..credit import workbench as cw
from .registry import Tool, ToolContext


def handler(args: dict, ctx: ToolContext) -> dict:
    from ..credit.external import get_external_checks
    from ..credit.masking import mask_obj
    store, case, _ = cw.case_info(ctx)
    result = mask_obj(get_external_checks(store, case["case_id"]))
    if result.get("stop"):
        result["stop"] = f"{result.get('stop_reason') or '聯徵顯示拒絕往來'}：依內規不能承作，請說明原因後停止。"
    if ctx.session is None:
        return result
    r = cw.report(ctx)
    data = dict(r.sections["c2_borrower"].data or {})
    data["external"] = result
    return cw.record(ctx, "get_external_checks", result, section_data={"c2_borrower": data})


def summarize(r: dict) -> str:
    j = r.get("jcic") or {}
    w = "；".join(r.get("warnings", [])[:2])
    return (f"模擬聯徵：他行借款 {len(j.get('other_bank_loans', []))} 筆、逾期 {j.get('overdue_12m', 0)}、"
            f"退票 {j.get('bounced_checks_12m', 0)}" + (f"；{w}" if w else ""))


TOOL = Tool(
    name="get_external_checks",
    description="查模擬聯徵與外部資料：他行借款餘額、近 12 個月逾期與退票、拒絕往來、近 3 個月被查詢次數、負責人信用摘要、公司登記異動、訴訟、勞動與環保裁罰、負面新聞。全部是模擬資料，只能用在本案。拒絕往來就停止。",
    input_schema={"type": "object", "properties": {}},
    requires_confirmation=False, handler=handler, summarize=summarize,
)
