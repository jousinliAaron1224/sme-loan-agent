"""流程 A：讀授信案件（F-53）。申請金額、用途、期限、還款方式、擔保、保證人、已收文件；案號取自 session（ctx.customer_id）。"""
from __future__ import annotations

from ..credit import workbench as cw
from .registry import Tool, ToolContext


def handler(args: dict, ctx: ToolContext) -> dict:
    from ..credit.masking import mask_obj
    store, case, borrower = cw.case_info(ctx)
    result = mask_obj({"case": case, "borrower_name": borrower.get("name"), "industry": borrower.get("industry_label"),
                       "available_collaterals": store.customer_collaterals(case["customer_id"]),
                       "as_of": str(store.as_of), "note": "模擬資料"})
    return cw.record(ctx, "get_credit_case", result) if ctx.session is not None else result


def summarize(r: dict) -> str:
    c = r["case"]
    return (f"{c['case_id']} {r['borrower_name']}：{c.get('purpose_text', '')} NT${c['requested_amount']:,}，"
            f"{c.get('tenor_months')} 個月，{'擔保' if c.get('secured') else '無擔保'}")


TOOL = Tool(
    name="get_credit_case",
    description="讀目前這個授信案件：申請金額、用途、期限、還款方式、是否擔保、擔保品、保證人、是否申請信保、已收文件。不用參數（案號就是目前選的案件）。",
    input_schema={"type": "object", "properties": {}},
    requires_confirmation=False, handler=handler, summarize=summarize,
)
