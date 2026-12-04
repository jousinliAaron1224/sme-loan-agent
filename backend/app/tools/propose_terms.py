"""流程 A：授信條件建議（F-65）。建議額度、期限、還款方式、示範利率區間（依評等查表）、承諾條件、核決層級。是建議，不是核准（鐵律 13）。"""
from __future__ import annotations

from ..bank.store import BankError
from ..credit import workbench as cw
from .registry import Tool, ToolContext


def handler(args: dict, ctx: ToolContext) -> dict:
    from ..credit.scoring import score_credit
    from ..credit.terms import propose_terms
    store, case, _ = cw.case_info(ctx)
    r = cw.report(ctx) if ctx.session is not None else None
    if r is not None:
        cw.require_editable(r)
    res = cw.engine_results(store, case, r)
    score = (r.results.get("score_credit") if r is not None else None) or score_credit(store, case["case_id"], res)
    amount = int(args.get("amount") or case["requested_amount"])
    if amount <= 0:
        raise BankError("建議額度要大於 0")
    result = propose_terms(store, case["case_id"], amount, res["need"], score, case_override=case,
                           conditions=args.get("conditions"), tenor_months=args.get("tenor_months"))
    if r is None:
        return result
    r.edits_since_check = True
    return cw.record(ctx, "propose_terms", result, section_data={"c12_terms": result})


def summarize(r: dict) -> str:
    return (f"建議 NT${r.get('amount', 0):,}、{r.get('tenor_months')} 個月、利率區間 {r.get('rate_band')}、"
            f"核決層級 {r.get('approval_level')}（建議，不是核准）")


TOOL = Tool(
    name="propose_terms",
    description="產生授信條件建議：額度（amount；不填＝申請金額；不應超過 estimate_credit_need 的上限）、期限、還款方式、依評等查表的示範利率區間、承諾條件（conditions，例如「主要收款帳戶移入本行」「每兩個月提供 401」）、核決層級。這是建議，不是核准。改額度或條件時再呼叫一次。",
    input_schema={"type": "object", "properties": {
        "amount": {"type": "number", "description": "建議額度（元）"},
        "tenor_months": {"type": "number"},
        "conditions": {"type": "array", "items": {"type": "string"}, "description": "承諾條件"},
    }},
    requires_confirmation=False, handler=handler, summarize=summarize,
)
