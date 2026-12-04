"""流程 A：文件齊備檢查（F-54）。依示範內規（KB-CR-03）按金額、期限、擔保產生應備清單，跟已收文件比對。
缺件時結果帶 stop：Agent 不往下做徵信，改列缺件清單（R-C01）。"""
from __future__ import annotations

from ..credit import workbench as cw
from .registry import Tool, ToolContext


def handler(args: dict, ctx: ToolContext) -> dict:
    from ..credit.documents import check_documents
    store, case, _ = cw.case_info(ctx)
    result = check_documents(store, case["case_id"], case_override=case)
    if not result.get("complete"):
        names = "、".join(f"{m['code']} {m['name']}" for m in result.get("missing", []))
        result["stop"] = (f"文件不齊（缺 {names}）：依徵信作業規定，資料不齊不辦理徵信。"
                          "請列出缺件清單與理由給 RM，不要往下做財務分析或寫報告。")
    return cw.record(ctx, "check_documents", result) if ctx.session is not None else result


def summarize(r: dict) -> str:
    if r.get("complete"):
        return f"應備 {len(r.get('required', []))} 項，齊全"
    return "缺件：" + "、".join(m["code"] for m in r.get("missing", []))


TOOL = Tool(
    name="check_documents",
    description="檢查這個案件的應備文件是否齊全（依示範銀行的應備文件清單 KB-CR-03：金額、擔保、信保、保證人、3,000 萬會計師查核門檻）。回傳應備清單、已收、缺件與理由；有缺件時不要往下做徵信。",
    input_schema={"type": "object", "properties": {}},
    requires_confirmation=False, handler=handler, summarize=summarize,
)
