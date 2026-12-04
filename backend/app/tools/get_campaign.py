"""流程 D：讀活動目標、商品與目前狀態（F-130，變更文件 16.7）。"""
from __future__ import annotations

from . import marketing_workbench as mw
from .registry import Tool, ToolContext


def handler(args: dict, ctx: ToolContext) -> dict:
    camp, ex = mw.campaign_of(ctx)
    mw.sync_compliance(camp)
    pol = mw.policy()
    result = {
        "campaign_id": camp.campaign_id, "title": camp.title, "tag": camp.tag, "purpose": camp.purpose,
        "status": camp.status, "budget": camp.budget, "period_start": camp.period_start, "period_end": camp.period_end,
        "channels": list(camp.channels), "opportunity_id": camp.opportunity_id,
        "segment_conditions": [c.public() for c in camp.segment.conditions],
        "products": [{"product_id": p.get("product_id"), "name": p.get("name"), "rr": p.get("rr"),
                      "currency": p.get("currency"),
                      "may_pay_from_capital": (p.get("distribution") or {}).get("may_pay_from_capital"),
                      "doc_id": p.get("doc_id")} for p in mw.products_of(camp)],
        "policy": {k: pol.get(k) for k in ("sms_max_chars", "max_leads_per_advisor", "contact_due_days",
                                           "opt_out_text", "bank_name", "elderly_age")},
        "as_of": mw.as_of(), "segment_count": camp.segment.count, "funnel": mw.funnel_summary(camp),
        "copies": {ch: {"passed": c.passed, "version": c.version} for ch, c in camp.copies.items()},
        "compliance": mw.compliance_text(camp), "approval": (camp.approval or {}).get("status", "none"),
    }
    ex.add_facts(result)
    result["_events"] = [mw.mark_step(camp, 1)]
    return result


def summarize(r: dict) -> str:
    names = "、".join(p.get("name") or "" for p in r.get("products") or []) or "未指定"
    return f"{r['campaign_id']} {r['title']}・商品 {names}"


TOOL = Tool(
    name="get_campaign",
    description="讀這個行銷活動的目標、商品（含風險等級 RR）、預算、期間、通路與目前狀態（客群、漏斗、文案、法遵、主管核准）。每次開始先呼叫。",
    input_schema={"type": "object", "properties": {}},
    requires_confirmation=False, handler=handler, summarize=summarize,
)
