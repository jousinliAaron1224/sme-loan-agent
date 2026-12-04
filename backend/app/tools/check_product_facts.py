"""流程 C1：商品資料核對（F-106）——純程式（`compliance.products.check_product_facts`），不經模型。
文件寫的風險等級、幣別、配息、保本、費用跟貨架不一致 → R-CP08（BLOCK）；宣傳的商品不在貨架 → R-CP09（BLOCK）。"""
from __future__ import annotations

from ..bank.store import BankError
from . import _compliance_common as cc
from .registry import Tool, ToolContext

PRODUCT_RULES = {"R-CP08", "R-CP09"}


def handler(args: dict, ctx: ToolContext) -> dict:
    from ..compliance import products
    case = cc.case_of(ctx)
    cc.require_editable(case)
    v = case.current()
    if v is None:
        raise BankError("還沒有文件文字：先呼叫 extract_text")
    items = cc.shelf()
    st = cc.state(ctx)
    mentions = st.get("mentions")
    if mentions is None:
        mentions = list(products.classify_document(v.pages, items).get("mentions") or [])
    results = products.check_product_facts(v.pages, list(case.products), mentions, items, cc.cp_store().policy)
    results = cc.expand_occurrences(results, v.pages, case.products, mentions)
    added = cc.replace_rule_findings(case, results, PRODUCT_RULES)
    case.product_check = cc.product_rows(v.pages, case.products, mentions)
    rows = [{"finding_id": f.finding_id, "rule_id": f.rule_id, "severity": f.severity, "page": f.page, "quote": f.quote,
             "message": f.message} for f in added]
    return {"count": len(rows), "results": rows, "product_check": case.product_check,
            "_events": cc.progress(ctx, cc.C1_STEPS, 2, True) + cc.finding_events(added)}


def summarize(r: dict) -> str:
    if not r["count"]:
        return "商品資料都跟貨架一致"
    return f"商品核對 {r['count']} 條不符：" + "；".join(f"{x['rule_id']} {x['message']}" for x in r["results"][:3])


TOOL = Tool(
    name="check_product_facts",
    description="核對文件寫的商品事實（風險等級、計價幣別、配息頻率、是否保本、費用）跟貨架資料，以及商品是否在貨架上（R-CP08、R-CP09）。"
                "純程式規則，結果不能改、不能刪。",
    input_schema={"type": "object", "properties": {}},
    requires_confirmation=False, handler=handler, summarize=summarize,
)
