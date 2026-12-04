"""流程 E：客戶版與送法遵（F-170，鐵律 26）。從理專版產生客戶版（Report.client_sections：段落 0、1、2 簡化、5 觀點與一句理由、6、附；
沒有第 7 段、刪內部用語、客戶版聲明含基金警語），跑一次客戶版規則檢查，再送流程 C 的共用法遵關卡
（compliance.store.get_store().create_case(..., source_workflow="research_report")）。C 不可用時回固定 mock 結果（修改後同意）。"""
from __future__ import annotations

from ..bank.store import BankError
from . import research_workbench as rw
from .registry import Tool, ToolContext


def make_client(r, actor: dict | None = None) -> dict:
    from ..auth.deps import actor_of
    from ..wealth import audit
    rw.require_editable(r)
    if not r.last_check or r.last_check.get("block_count") or rw.extra(r)["edits_since_check"]:
        raise BankError("理專版的最新規則檢查要沒有 BLOCK（改過要重跑）才能產生客戶版")
    r.client_sections = rw.build_client(r)
    check = rw.run_check(r, "client")
    rw.send_to_compliance(r)
    name, uid = actor_of(actor, r.author or "研究員")
    audit.append(name, "send_compliance", r.report_id, {"case_id": r.compliance.case_id}, actor_id=uid)
    return {"status": "sent", "report_id": r.report_id, "client_sections": [s.public(r.report_id) for s in r.client_sections],
            "client_check": {k: check.get(k) for k in ("block_count", "warn_count", "blocks", "warns")},
            "compliance": r.compliance.public()}


def handler(args: dict, ctx: ToolContext) -> dict:
    r = rw.report_of(ctx)
    res = make_client(r, getattr(ctx.session, "actor", None))
    res["_events"] = [rw.section_event(r, [s.section_id for s in r.client_sections])]
    return res


def summarize(res: dict) -> str:
    c = res["compliance"]
    return f"客戶版已送法遵 {c['case_id']}" + ("（修改後同意）" if c["status"] == "signed" else "（待法遵核決）")


TOOL = Tool(
    name="make_client_version",
    description="【流程 E 投研】從理專版產生客戶版（白話、刪掉理專面談重點與內部用語、加警語、不點名個別證券價位），並自動送法遵審查（流程 C）。理專版最新規則檢查沒有 BLOCK 才能產生。",
    input_schema={"type": "object", "properties": {}},
    requires_confirmation=False, handler=handler, summarize=summarize,
)
