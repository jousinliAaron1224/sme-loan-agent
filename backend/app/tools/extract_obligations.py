"""流程 C2：義務擷取（F-113，鐵律 21）。Agent 把法規拆成「本行要做到的事」，每條附條號與原文片段；
程式驗證：原文片段（正規化後）要在法規全文裡找得到、條號格式要對；驗不過的丟掉，並在步驟面板說明。
編號 OB-<法規>-<序號>（OB-RF01-01）。重跑會整批取代上一次的義務（法遵人員改過的也一起重來）。"""
from __future__ import annotations

import re

from ..bank.store import BankError
from . import _compliance_common as cc
from .registry import Tool, ToolContext

_NUM = r"[0-9０-９一二三四五六七八九十百零〇]+"
ARTICLE = re.compile(
    rf"^(第\s*{_NUM}\s*(條|點|項|款|章|節)(\s*之\s*{_NUM})?(\s*第\s*{_NUM}\s*(項|款|目))*"
    rf"|{_NUM}\s*[、.．](\s*[（(]\s*{_NUM}\s*[）)])?"
    rf"|[（(]\s*{_NUM}\s*[）)]"
    rf"|原則\s*{_NUM})$")


def valid_article(article: str) -> bool:
    return bool(ARTICLE.match((article or "").strip()))


def handler(args: dict, ctx: ToolContext) -> dict:
    from ..compliance.rules import find_quote
    from ..compliance.types import Obligation
    reg = cc.reg_of(ctx)
    if reg.status == "noticed":
        raise BankError(f"{reg.reg_id} 已發出通報單，不能重新擷取義務")
    items = args.get("obligations") or []
    if not isinstance(items, list) or not items:
        raise BankError("obligations 是空的：請列出法規裡本行要做到的事，每條附條號與原文片段")
    tag = reg.reg_id.replace("-", "")
    kept, dropped = [], []
    for i, it in enumerate(items, 1):
        it = it if isinstance(it, dict) else {}
        article, quote, summary = (str(it.get(k) or "").strip() for k in ("article", "quote", "summary"))
        if not quote or (find_quote([reg.full_text], quote) or find_quote([cc.mask(reg.full_text)], quote)) is None:
            dropped.append({"index": i, "article": article, "quote": cc.mask(quote)[:60], "reason": "原文片段在法規全文裡找不到"})
            continue
        if not valid_article(article):
            dropped.append({"index": i, "article": article, "quote": cc.mask(quote)[:60],
                            "reason": "條號格式不對（例如「第 5 條第 2 項」「三、(二)」「第 3 點」）"})
            continue
        if not summary:
            dropped.append({"index": i, "article": article, "quote": cc.mask(quote)[:60], "reason": "沒有寫本行要做到的事"})
            continue
        original = find_quote([reg.full_text], quote)
        kept.append(Obligation(ob_id=f"OB-{tag}-{len(kept) + 1:02d}", reg_id=reg.reg_id, article=article,
                               quote=cc.mask(original[1] if original else quote), summary=cc.mask(summary)))
    if not kept:
        raise BankError("沒有一條義務通過驗證：" + "；".join(f"第 {d['index']} 條 {d['reason']}" for d in dropped))
    reg.obligations = kept
    reg.affected_products, reg.impact = [], None
    if reg.status != "noticed":
        reg.status = "new"
    events = cc.progress(ctx, cc.C2_STEPS, 2, True, f"丟掉 {len(dropped)} 條驗證沒過的義務" if dropped else "")
    return {"count": len(kept), "dropped": dropped,
            "obligations": [{"ob_id": o.ob_id, "article": o.article, "quote": o.quote, "summary": o.summary} for o in kept],
            "next": "接著呼叫 find_related_policies 找候選內規段落。",
            "_events": events + [cc.reg_event(reg, "obligations_updated")]}


def summarize(r: dict) -> str:
    s = f"義務 {r['count']} 條（原文片段都在法規全文裡 ✓）"
    if r["dropped"]:
        s += f"；丟掉 {len(r['dropped'])} 條：" + "；".join(d["reason"] for d in r["dropped"][:2])
    return s


TOOL = Tool(
    name="extract_obligations",
    description="把法規拆成本行要做到的事（義務）。每條附條號（article，例如「第 5 條第 2 項」「三、」）、法規原文逐字片段（quote）、"
                "一句話摘要（summary）。程式驗證原文片段在法規全文裡，驗不過的丟掉。",
    input_schema={"type": "object", "properties": {"obligations": {"type": "array", "items": {"type": "object", "properties": {
        "article": {"type": "string"}, "quote": {"type": "string"}, "summary": {"type": "string"}},
        "required": ["article", "quote", "summary"]}}}, "required": ["obligations"]},
    requires_confirmation=False, handler=handler, summarize=summarize,
)
