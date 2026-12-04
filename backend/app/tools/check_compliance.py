"""流程 B：合規檢查（F-23、F-25）。規則是純程式（app.wealth.compliance），不經模型（架構鐵律 9）。
每次結果只增不改地存進建議書的 compliance_history，並送 compliance_result 事件給前端。"""
from __future__ import annotations

import datetime as dt

from ..bank.store import BankError
from ..wealth import workbench as wb
from .registry import Tool, ToolContext


GR_RULE = "GR-OUTPUT"


def _guardrails_layer(p, result: dict) -> None:
    """F-34 (a)：規則檢查之後，建議書文字再過一次 Guardrails（source=OUTPUT）。被擋算 BLOCK，跟規則共用修正迴圈。
    AWS 失敗時 cloud 層會退回離線規則並標 fallback；完全失敗就在結果裡標錯誤（看得出來，不默默通過）。"""
    from ..cloud import get_cloud
    from ..cloud.base import CloudError
    text = "\n".join(s.text for s in p.sections.values() if s.writable and s.text)
    entry = {"rule_id": GR_RULE, "title": "Bedrock Guardrails 第二層檢查", "severity": "BLOCK",
             "basis": ["KB-POL-04"], "layer": "guardrails"}
    try:
        gr = get_cloud().guardrails.check(text, "OUTPUT")
    except CloudError as exc:
        entry.update(status="error", severity="INFO", message=f"Guardrails 沒有完成：{exc}", evidence={})
        result["results"].append(entry)
        result["guardrails"] = {"error": str(exc)}
        return
    result["guardrails"] = {k: gr.get(k) for k in ("service", "mode", "action", "findings", "fallback", "error")
                            if gr.get(k) is not None}
    if gr.get("action") == "GUARDRAIL_INTERVENED":
        reasons = "；".join(f"{f.get('type', '')}：{f.get('text', '')}" for f in gr.get("findings", []))
        entry.update(status="fail", message=f"Guardrails 攔下：{reasons}", evidence={"findings": gr.get("findings", [])})
        result["block_count"] = result.get("block_count", 0) + 1
        result.setdefault("blocks", []).append(GR_RULE)
    else:
        entry.update(status="pass", message=f"Guardrails 沒有攔下（{gr.get('mode', '')}）", evidence={})
    if gr.get("fallback"):
        entry["message"] += f"（{gr['fallback']}）"
    result["results"].append(entry)


def run_check(p, store, client: dict, age: int, plan_id: str) -> dict:
    from ..wealth.compliance import check_compliance
    if plan_id not in p.plan_inputs:
        raise BankError(f"沒有這個方案：{plan_id}")
    p.recommended_plan_id = plan_id
    result = check_compliance(p.compliance_input(store, client, age, plan_id), store)
    _guardrails_layer(p, result)
    result.setdefault("plan_id", plan_id)
    result.setdefault("checked_at", dt.datetime.now().isoformat(timespec="seconds"))
    result["round"] = len(p.compliance_history) + 1
    p.compliance_history.append(result)
    p.edits_since_check = False
    if result.get("block_count"):
        p.revision_round += 1
    return result


def handler(args: dict, ctx: ToolContext) -> dict:
    store, client, age = wb.client_info(ctx)
    p = wb.proposal(ctx)
    wb.require_editable(p)
    result = run_check(p, store, client, age, args.get("plan_id") or p.recommended_plan_id)
    max_rounds = store.policy.get("max_revision_rounds", 3)
    out = dict(result)
    out["revision_round"] = p.revision_round
    out["max_revision_rounds"] = max_rounds
    out["unaddressed_warns"] = p.unaddressed_warns()
    if result.get("block_count") and p.revision_round >= max_rounds:
        out["next"] = "已修正 3 輪仍有 BLOCK：停止修改，把剩下的問題與建議做法交給理專決定。"
    elif result.get("block_count"):
        out["next"] = "有 BLOCK：修改方案（build_allocation）或文字（write_section）後再檢查。"
    elif out["unaddressed_warns"]:
        out["next"] = "沒有 BLOCK；請在 s7_suitability 說明這些 WARN（addresses）後再檢查一次。"
    else:
        out["next"] = "沒有 BLOCK，WARN 都已說明：可以請理專審閱後送出覆核。"
    out["_events"] = [{"type": "compliance_result", "proposal_id": p.proposal_id, "result": result},
                      wb.updated_event(p, ["s7_suitability"])]
    return out


def summarize(r: dict) -> str:
    return f"第 {r['round']} 次檢查（{r['plan_id']}）：BLOCK {r.get('block_count', 0)}、WARN {r.get('warn_count', 0)}"


TOOL = Tool(
    name="check_compliance",
    description="對建議方案與整份建議書做合規檢查（R-W01～R-W15，純程式規則，結果不能修改）。回傳每條規則的結果（BLOCK／WARN／INFO、訊息、證據、依據）。有 BLOCK 就要修正再檢查，最多 3 輪。",
    input_schema={"type": "object", "properties": {"plan_id": {"type": "string", "description": "沒填 = 建議方案"}}},
    requires_confirmation=False, handler=handler, summarize=summarize,
)
