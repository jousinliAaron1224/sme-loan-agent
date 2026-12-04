"""流程 C1：建議結論（F-109）。結論由程式依發現事項算（`compliance.opinion.suggest_conclusion`）——
有未處理或採納後仍在的 BLOCK → 不同意；只剩 WARN → 修改後同意；都沒有 → 同意。**只是建議**（鐵律 20），
結論由法遵人員選、主管簽署。Agent 只寫 2～3 句摘要（不能寫「本文件合法」「保證不會被罰」）。"""
from __future__ import annotations

from ..bank.store import BankError
from ..compliance.types import CONCLUSION_LABEL
from . import _compliance_common as cc
from .registry import Tool, ToolContext
from .suggest_rewrite import FORBIDDEN_CLAIMS


def handler(args: dict, ctx: ToolContext) -> dict:
    case = cc.case_of(ctx)
    cc.require_editable(case)
    summary = str(args.get("summary") or "").strip()
    if any(w in summary for w in FORBIDDEN_CLAIMS):
        raise BankError("摘要不能寫「本文件合法」「保證不會被罰」這類保證；結論由法遵人員決定")
    suggested = cc.update_suggested(case)
    case.opinion.summary = cc.mask(summary)
    if case.status == "pending":
        case.status = "ai_done"
    st = cc.state(ctx)
    note = str(args.get("ai_note") or "").strip()
    if not note and not st.get("ai_added"):
        note = "AI 沒有提出規則以外的語意問題"
    events = cc.progress(ctx, cc.C1_STEPS, 5, True, note) if 5 not in st["done"] else []
    events += cc.progress(ctx, cc.C1_STEPS, 7, True)
    events.append(cc.opinion_event(case))
    return {"suggested": suggested, "suggested_label": CONCLUSION_LABEL[suggested],
            "block_count": case.opinion.block_count, "warn_count": case.opinion.warn_count,
            "findings": len(case.findings), "unverified": len(case.unverified), "status": case.status,
            "note": "這只是建議結論；結論由法遵人員選、法遵主管簽署。", "_events": events}


def summarize(r: dict) -> str:
    return f"建議結論：{r['suggested_label']}（BLOCK {r['block_count']}、WARN {r['warn_count']}）"


TOOL = Tool(
    name="compose_opinion",
    description="初審最後一步：程式依發現事項算出建議結論（同意／修改後同意／不同意），並存你寫的 2～3 句摘要。"
                "結論只是建議，由法遵人員選、主管簽署；摘要不能寫「本文件合法」「保證不會被罰」。",
    input_schema={"type": "object", "properties": {
        "summary": {"type": "string", "description": "給法遵人員參考的 2～3 句摘要"},
        "ai_note": {"type": "string", "description": "選填：AI 判讀這一步的說明（例如沒有發現語意問題）"}},
        "required": ["summary"]},
    requires_confirmation=False, handler=handler, summarize=summarize,
)
