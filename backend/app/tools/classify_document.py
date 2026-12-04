"""流程 C1：文件分類與商品辨識（F-104）。程式先用關鍵字判斷類型、比對貨架商品（`compliance.products.classify_document`）；
程式判斷不出來時才用 Agent 給的 doc_type，並標「AI 判斷」（doc_type_by=ai）。法遵人員手動改過（manual）就不覆蓋。"""
from __future__ import annotations

from ..bank.store import BankError
from ..compliance.types import DOC_TYPES
from . import _compliance_common as cc
from .registry import Tool, ToolContext

LABEL = {"fund": "基金", "credit_card": "信用卡", "deposit": "存款", "fx": "外幣", "insurance": "保險", "brand": "一般形象", "other": "其他"}


def handler(args: dict, ctx: ToolContext) -> dict:
    from ..compliance import products
    case = cc.case_of(ctx)
    v = case.current()
    if v is None:
        raise BankError("還沒有文件文字：先呼叫 extract_text")
    items = cc.shelf()
    res = products.classify_document(v.pages, items)
    by = res.get("by")
    if case.doc_type_by == "manual":
        doc_type, by = case.doc_type, "manual"
    elif res.get("doc_type") and by:
        doc_type = res["doc_type"]
    elif args.get("doc_type") in DOC_TYPES:
        doc_type, by = args["doc_type"], "ai"
    else:  # 程式判斷不出來、Agent 也沒給：維持送審時的類型
        doc_type, by = case.doc_type or "other", case.doc_type_by or "rule"
        if args.get("doc_type") is None:
            cc.state(ctx)["need_ai_type"] = True
    if not case.locked:
        case.doc_type, case.doc_type_by = doc_type, by
        case.products = list(res.get("product_ids") or [])
    cc.state(ctx)["mentions"] = list(res.get("mentions") or [])
    names = {p["product_id"]: p["name"] for p in items}
    return {"doc_type": doc_type, "doc_type_label": LABEL.get(doc_type, doc_type), "by": by,
            "product_ids": case.products, "products": [{"product_id": p, "name": names.get(p, "")} for p in case.products],
            "mentions": [m.get("name") if isinstance(m, dict) else m for m in res.get("mentions") or []
                         if not (isinstance(m, dict) and m.get("on_shelf"))],
            "_events": cc.progress(ctx, cc.C1_STEPS, 2, False)}


def summarize(r: dict) -> str:
    prods = "、".join(f"{p['product_id']} {p['name']}" for p in r["products"]) or "沒有貨架商品"
    extra = f"；另提到 {len(r['mentions'])} 個不在貨架的名稱" if r["mentions"] else ""
    return f"{r['doc_type_label']}（{'AI 判斷' if r['by'] == 'ai' else '人工指定' if r['by'] == 'manual' else '程式判斷'}）；{prods}{extra}"


TOOL = Tool(
    name="classify_document",
    description="判斷文件類型（fund 基金、credit_card 信用卡、deposit 存款、fx 外幣、insurance 保險、brand 一般形象、other 其他）"
                "並找出文件提到的貨架商品。程式先判斷；程式判斷不出來時才採用你給的 doc_type（標成 AI 判斷）。",
    input_schema={"type": "object", "properties": {
        "doc_type": {"type": "string", "enum": list(DOC_TYPES), "description": "選填：程式判斷不出來時你認為的類型"}}},
    requires_confirmation=False, handler=handler, summarize=summarize,
)
