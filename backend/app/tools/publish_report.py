"""流程 E：主管發布（F-171、F-172，鐵律 26）。需要確認，**只有研究主管（或管理員）能按確認**：handler 檢查 ctx.session.actor
的角色（RESEARCH_PUBLISH_ROLES）；API 另有 POST /api/research/reports/{id}/publish/decision 在串流前就回 403。
發布條件：最新規則檢查沒有 BLOCK、AI 審稿員 high 都處理、客戶版法遵已核決。發布後鎖定、寫稽核，理專版加進知識庫
（doc_id＝報告編號、category「研究」；重置 Demo 時移除）。"""
from __future__ import annotations

from ..bank.store import BankError
from . import research_workbench as rw
from .registry import Tool, ToolContext


def _gate(ctx: ToolContext):
    r = rw.get_report(ctx.customer_id, create=False)
    if r is None:
        raise BankError("還沒有這份月報")
    rw.require_editable(r)
    rw.sync_compliance(r)
    problems = rw.publish_problems(r)
    if problems:
        raise BankError("不能發布：" + "；".join(problems))
    return r


def describe_action(args: dict, ctx: ToolContext) -> dict:
    r = _gate(ctx)
    changed = [i.public() for i in r.house_view.items if i.changed] if r.house_view else []
    return {"title": "研究主管發布月報", "fields": [
        {"label": "報告", "value": f"{r.report_id} {r.title}"},
        {"label": "資料基準日", "value": r.as_of},
        {"label": "觀點變更", "value": "、".join(f"{i['label']} {i['prev_view_label']}→{i['view_label']}" for i in changed) or "全部沿用上月"},
        {"label": "規則檢查", "value": f"第 {r.last_check['round']} 次：BLOCK 0、WARN {r.last_check.get('warn_count', 0)}"},
        {"label": "AI 審稿員", "value": f"{len(r.review_questions)} 題，high 都已處理"},
        {"label": "客戶版法遵", "value": f"{r.compliance.case_id}：{r.compliance.conclusion}"},
        {"label": "發布後", "value": "報告鎖定；理專版加入知識庫（流程 B 可引用）、理專首頁出現公告"},
        {"label": "確認人", "value": "只有研究主管能按確認"},
    ]}


def handler(args: dict, ctx: ToolContext) -> dict:
    from ..auth.deps import actor_of
    from ..auth.roles import RESEARCH_PUBLISH_ROLES, role_name
    from ..kb.search import add_runtime_document
    from ..wealth import audit
    actor = getattr(ctx.session, "actor", None)
    role = actor.get("role") if isinstance(actor, dict) else None
    if role not in RESEARCH_PUBLISH_ROLES:
        raise BankError(f"只有「{role_name('research_head')}」能確認發布（目前登入：{role_name(role) if role else '未知'}）")
    r = _gate(ctx)
    name, uid = actor_of(actor, "研究主管")
    kb = add_runtime_document(rw.kb_document(r))
    ids = [p.id for p in kb.passages if p.doc_id == r.report_id]
    r.status, r.locked, r.published_by, r.published_at = "published", True, name, rw.now_text()
    rw.rstore().save(r)
    rw.extra(r)["publish_request"] = None
    rw.extra(r)["progress"][8] = True
    audit.append(name, "publish", r.report_id, {"check_round": r.last_check["round"], "kb_doc_id": r.report_id,
                                                "compliance_case": r.compliance.case_id}, actor_id=uid)
    return {"status": "published", "report_id": r.report_id, "report_status": "published", "kb_doc_id": r.report_id,
            "kb_passages": ids, "_events": [rw.section_event(r, ["s0"])]}


TOOL = Tool(
    name="publish_report",
    description="【流程 E 投研】請研究主管發布月報（會跳確認卡，只有研究主管能按確認）。條件：最新規則檢查沒有 BLOCK、AI 審稿員的 high 都已處理、客戶版法遵已核決。只在研究員明確說要送主管發布時呼叫。",
    input_schema={"type": "object", "properties": {"note": {"type": "string", "description": "給研究主管的備註"}}},
    requires_confirmation=True, handler=handler, describe_action=describe_action,
)
