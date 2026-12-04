"""流程 A：送審（F-66）。需要 RM 確認（鐵律 3、13）；沒有 BLOCK、WARN 都有說明、AI 審查做過且 high 問題都由 RM 回覆才能送（T-HN-049）。"""
from __future__ import annotations

from ..bank.store import BankError
from ..credit import workbench as cw
from .registry import Tool, ToolContext


def _gate(ctx: ToolContext):
    r = cw.report(ctx, create=False)
    if r is None:
        raise BankError("還沒有授信報告")
    problems = r.submit_problems()
    if problems:
        raise BankError("不能送審：" + "；".join(problems))
    return r


def describe_action(args: dict, ctx: ToolContext) -> dict:
    r = _gate(ctx)
    terms, score = r.results.get("propose_terms") or {}, r.results.get("score_credit") or {}
    cv, check = r.results.get("cross_validate") or {}, r.latest_check
    warns = [x for x in check["results"] if x.get("status") == "fail" and x.get("severity") == "WARN"]
    fields = [
        {"label": "案號", "value": r.case_id},
        {"label": "借戶", "value": r.borrower_name},
        {"label": "建議額度", "value": f"NT${terms.get('amount', 0):,}（{terms.get('tenor_months')} 個月）"},
        {"label": "內部評等", "value": str(score.get("rating"))},
        {"label": "核決層級", "value": str(terms.get("approval_level"))},
        {"label": "疑點", "value": f"high {cv.get('high_count', 0)}、medium {cv.get('medium_count', 0)}、low {cv.get('low_count', 0)}"},
        {"label": "合規檢查", "value": f"第 {check['round']} 次：BLOCK 0、WARN {len(warns)}"},
        {"label": "AI 審查員", "value": f"{len(r.review_questions)} 題，high 都已由 RM 回覆"},
        {"label": "送審後", "value": "狀態改為「待審查部審查」並鎖定；是否核貸由審查部決定"},
    ]
    return {"title": "送審查部審查", "fields": fields}


def handler(args: dict, ctx: ToolContext) -> dict:
    r = _gate(ctx)
    from ..wealth import audit
    from ..auth.deps import actor_of
    name, uid = actor_of(getattr(ctx.session, "actor", None), r.rm_name)  # F-94
    r.status = "pending_review"
    r.review = {"submitted_by": name, "note": args.get("note", ""), "submitted_at": audit.now_text()}
    audit.append(name, "submit", r.report_id, {"case_id": r.case_id, "check_round": (r.latest_check or {}).get("round")}, actor_id=uid)
    return {"status": "submitted", "report_id": r.report_id, "report_status": r.status,
            "_events": [cw.updated_event(r, ["c0_cover"])]}


TOOL = Tool(
    name="submit_credit_case",
    description="把授信報告送審查部（會跳確認卡，RM 按確認才送出）。只有最新合規檢查沒有 BLOCK、WARN 都已說明、AI 審查員的 high 問題都由 RM 回覆時才能送。只在 RM 明確說要送審時呼叫。",
    input_schema={"type": "object", "properties": {"note": {"type": "string", "description": "給審查部的備註"}}},
    requires_confirmation=True, handler=handler, describe_action=describe_action,
)
