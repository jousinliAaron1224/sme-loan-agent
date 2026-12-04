"""流程 C1：送主管核決、簽署法遵審查意見書（F-110，鐵律 20）。

`requires_confirmation=True`：確認卡顯示案號、文件、版本、結論、BLOCK／WARN 數、不採納的項目與理由。
**只有法遵主管（或管理員）能按確認**：`api_compliance.check_action_role` 在 /api/actions 先擋（403）；
handler 也用 `ctx.session.actor` 再檢查一次（錯誤訊息以 "forbidden：" 開頭）。簽署後狀態「已核決」並鎖定、寫稽核紀錄。
"""
from __future__ import annotations

from ..bank.store import BankError
from ..compliance.types import CONCLUSION_LABEL, CONCLUSIONS
from . import _compliance_common as cc
from .registry import Tool, ToolContext


def _gate(args: dict, ctx: ToolContext):
    case = cc.case_of(ctx)
    if case.locked or case.status == "signed":
        raise BankError(f"{case.case_id} 已核決並鎖定")
    if case.current() is None or case.opinion.suggested is None:
        raise BankError("還沒做 AI 初審（沒有建議結論），不能送核決")
    chosen = case.opinion.chosen or args.get("conclusion")
    if chosen not in CONCLUSIONS:
        raise BankError("法遵人員還沒選結論：請在畫面選結論、寫意見後按「送主管核決」")
    if args.get("conclusion") and args["conclusion"] != chosen:
        raise BankError(f"結論跟法遵人員選的不一樣（選的是「{CONCLUSION_LABEL[chosen]}」）；Agent 不能改結論")
    if chosen != case.opinion.suggested and not (case.opinion.comment or "").strip():
        raise BankError("選的結論跟建議結論不同，一定要寫理由")
    return case, chosen


def describe_action(args: dict, ctx: ToolContext) -> dict:
    case, chosen = _gate(args, ctx)
    rejected = [f for f in case.findings if f.decision == "reject"]
    pending = sum(1 for f in case.findings if f.decision == "pending")
    fields = [
        {"label": "案號", "value": case.case_id},
        {"label": "文件", "value": f"{case.title}（v{case.current().no}・{case.submitter_dept}）"},
        {"label": "結論", "value": f"{CONCLUSION_LABEL[chosen]}（建議結論：{CONCLUSION_LABEL.get(case.opinion.suggested, '')}）"},
        {"label": "發現事項", "value": f"BLOCK {case.opinion.block_count}、WARN {case.opinion.warn_count}；未處理 {pending} 條"},
        {"label": "不採納", "value": "；".join(f"{f.finding_id}：{f.reason}" for f in rejected) or "沒有"},
        {"label": "法遵意見", "value": case.opinion.comment or "（未填）"},
        {"label": "確認後", "value": "法遵主管簽署，狀態改為「已核決」並鎖定；只有法遵主管能按確認"},
    ]
    return cc.mask_obj({"title": "法遵審查意見書：送主管核決", "fields": fields, "notice": "本意見書由 AI 輔助產生，經法令遵循人員審閱"})


def handler(args: dict, ctx: ToolContext) -> dict:
    name, uid = cc.require_sign_role(ctx, "簽署法遵審查意見書")
    case, chosen = _gate(args, ctx)
    from ..wealth import audit
    op = case.opinion
    op.chosen = chosen
    op.signed_by = name or "法遵主管"
    op.signed_at = audit.now_text()
    case.status, case.locked = "signed", True
    detail = cc.mask_obj({"conclusion": chosen, "suggested": op.suggested, "version": case.current().no,
                          "block_count": op.block_count, "warn_count": op.warn_count, "comment": op.comment,
                          "rejected": [{"finding_id": f.finding_id, "reason": f.reason} for f in case.findings if f.decision == "reject"]})
    audit.append(op.signed_by, "sign_opinion", case.case_id, detail, actor_id=uid)
    return {"status": "signed", "case_id": case.case_id, "conclusion": chosen, "conclusion_label": CONCLUSION_LABEL[chosen],
            "signed_by": op.signed_by, "signed_at": op.signed_at, "_events": [cc.opinion_event(case)]}


def summarize(r: dict) -> str:
    return f"{r['case_id']} 已核決：{r['conclusion_label']}（{r['signed_by']} 簽署）"


TOOL = Tool(
    name="submit_opinion",
    description="把法遵審查意見書送法遵主管核決（會跳確認卡，只有法遵主管能按確認）。結論用法遵人員在畫面選的，你不能改；"
                "只在法遵人員按「送主管核決」或明確要求時呼叫。",
    input_schema={"type": "object", "properties": {
        "conclusion": {"type": "string", "enum": list(CONCLUSIONS), "description": "法遵人員選的結論（不填就用畫面上選的）"}}},
    requires_confirmation=True, handler=handler, describe_action=describe_action, summarize=summarize,
)
