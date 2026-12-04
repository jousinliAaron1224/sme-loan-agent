"""流程 C1：讀審查案件（F-100）——案號、文件、送審單位、版本、目前的發現與建議結論。全文用 extract_text 讀。"""
from __future__ import annotations

from . import _compliance_common as cc
from .registry import Tool, ToolContext


def handler(args: dict, ctx: ToolContext) -> dict:
    case = cc.case_of(ctx)
    v = case.current()
    findings = [{"finding_id": f.finding_id, "source": f.source, "severity": f.severity, "rule_id": f.rule_id,
                 "category": f.category, "page": f.page, "quote": f.quote, "message": f.message, "decision": f.decision,
                 "suggestion": f.suggestion, "recheck": f.recheck.get("status")} for f in case.findings]
    return cc.mask_obj({
        "case_id": case.case_id, "title": case.title, "doc_type": case.doc_type, "submitter_dept": case.submitter_dept,
        "purpose": case.purpose, "status": case.status, "file_kind": case.file_kind, "locked": case.locked,
        "version_no": v.no if v else 0, "page_count": len(v.pages) if v else 0, "products": case.products,
        "findings": findings, "unverified_count": len(case.unverified),
        "suggested": case.opinion.suggested, "chosen": case.opinion.chosen,
        "next": "還沒有版本或要讀全文時呼叫 extract_text。" if not v else "全文用 extract_text 讀。",
    })


def summarize(r: dict) -> str:
    return f"{r['case_id']} {r['title']}（v{r['version_no']}，發現 {len(r['findings'])} 條）"


TOOL = Tool(
    name="get_review_case",
    description="讀目前的法遵審查案件：案號、文件名、類型、送審單位、用途、版本、目前的發現事項與建議結論。初審第一步先呼叫。",
    input_schema={"type": "object", "properties": {}},
    requires_confirmation=False, handler=handler, summarize=summarize,
)
