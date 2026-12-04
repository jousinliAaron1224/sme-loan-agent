"""流程 A：借戶概況（F-53）。沿革、負責人、股東、關係企業、同一關係人、是否本行利害關係人、產業、員工數、資本額；個資遮罩（鐵律 16）。"""
from __future__ import annotations

from ..credit import workbench as cw
from .registry import Tool, ToolContext


def handler(args: dict, ctx: ToolContext) -> dict:
    from ..credit.masking import mask_obj
    store, case, borrower = cw.case_info(ctx)
    result = mask_obj(dict(borrower))
    result["is_interested_party"] = bool(borrower.get("bank_interested_party"))
    if ctx.session is None:
        return result
    r = cw.report(ctx)
    data = dict(r.sections["c2_borrower"].data or {})
    data["borrower"] = result
    return cw.record(ctx, "get_borrower_profile", result, section_data={"c2_borrower": data})


def summarize(r: dict) -> str:
    ip = "；**本行利害關係人**" if r.get("is_interested_party") else ""
    return f"{r.get('name')}：{r.get('industry_label')}，資本額 NT${r.get('capital', 0):,}，員工 {r.get('employees')} 人{ip}"


TOOL = Tool(
    name="get_borrower_profile",
    description="讀借戶概況：沿革、資本額、員工數、產業、負責人、股東、關係企業、同一關係人、是否為本行利害關係人（銀行法第 32、33 條）、是否中小企業。身分證字號與統編已遮罩。",
    input_schema={"type": "object", "properties": {}},
    requires_confirmation=False, handler=handler, summarize=summarize,
)
