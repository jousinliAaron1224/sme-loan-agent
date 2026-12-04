"""流程 A：授信合規檢查（F-62，README 13.5.1）。規則 R-C01～R-C15 是純程式（app.credit.compliance），不經模型（鐵律 9、T-HN-056）；
之後報告文字再過一次 Guardrails（跟流程 B 共用 `_guardrails_layer`）。結果格式跟流程 B 相同，只增不改地存進 compliance_history。"""
from __future__ import annotations

from ..bank.store import BankError
from ..credit import workbench as cw
from .check_compliance import _guardrails_layer
from .registry import Tool, ToolContext


def run_credit_check(r, store, case: dict) -> dict:
    from ..credit.compliance import check_credit_compliance
    from ..credit.limits import related_limits
    from ..credit.scoring import score_credit
    from ..wealth.audit import now_text
    terms = r.results.get("propose_terms")
    if not terms:
        raise BankError("還沒有授信條件建議（propose_terms），不能做合規檢查")
    res = cw.engine_results(store, case, r)
    score = r.results.get("score_credit") or score_credit(store, case["case_id"], {**res, "amount": terms["amount"]})
    related = related_limits(store, case["case_id"], terms["amount"], bool(case.get("secured")))
    ci = r.compliance_input({**res, "score": score, "terms": terms, "related": related, "checked_at": now_text()})
    result = check_credit_compliance(ci, store)
    _guardrails_layer(r, result)
    result["round"] = len(r.compliance_history) + 1
    result["case_id"] = r.case_id
    r.compliance_history.append(result)
    r.edits_since_check = False
    if result.get("block_count"):
        r.revision_round += 1
    r.sections["c13_compliance"].data = {"round": result["round"], "blocks": result.get("blocks", []),
                                         "warns": result.get("warns", [])}
    return result


def handler(args: dict, ctx: ToolContext) -> dict:
    store, case, _ = cw.case_info(ctx)
    r = cw.report(ctx)
    cw.require_editable(r)
    result = run_credit_check(r, store, case)
    max_rounds = store.policy.get("max_revision_rounds", 3)
    out = dict(result)
    out.update(revision_round=r.revision_round, max_revision_rounds=max_rounds, unaddressed_warns=r.unaddressed_warns())
    if result.get("block_count") and r.revision_round >= max_rounds:
        out["next"] = "已修正 3 輪仍有 BLOCK：停止修改，把剩下的問題與可行做法交給 RM 決定。"
    elif result.get("block_count"):
        out["next"] = "有 BLOCK：依規則訊息修正（改額度用 propose_terms、改文字用 write_section；條件要 RM 同意才改）後再檢查。"
    elif out["unaddressed_warns"]:
        out["next"] = "沒有 BLOCK；請在 c13_compliance 說明這些 WARN（addresses 填規則 ID）後再檢查一次。"
    elif not r.review_runs:
        out["next"] = "沒有 BLOCK，WARN 都已說明：接著呼叫 request_ai_review 請 AI 審查員提問。"
    elif r.unanswered_high():
        out["next"] = "請 RM 在「審查員提問」分頁回覆 high 問題；你不能替 RM 回答。"
    else:
        out["next"] = "沒有 BLOCK、WARN 都已說明、審查員的 high 問題 RM 都回覆了：可以請 RM 確認後送審。"
    out["_events"] = [{"type": "compliance_result", "proposal_id": r.report_id, "workflow_id": "credit_memo", "result": result},
                      cw.updated_event(r, ["c13_compliance"])]
    return out


def summarize(r: dict) -> str:
    return f"第 {r['round']} 次：BLOCK {r['block_count']}（{'、'.join(r.get('blocks', [])) or '無'}）、WARN {r['warn_count']}"


TOOL = Tool(
    name="check_credit_compliance",
    description="對目前的授信報告跑授信合規檢查（R-C01～R-C15，純程式），再過一次 Guardrails。回傳每條規則的結果與下一步。初稿完成一定要跑；有 BLOCK 就修正後再跑（最多 3 輪）。",
    input_schema={"type": "object", "properties": {}},
    requires_confirmation=False, handler=handler, summarize=summarize,
)
