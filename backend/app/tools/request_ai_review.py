"""流程 A：AI 審查員（F-64，鐵律 14）。用另一份系統提示詞經 LLM 閘道跑一次審查；**工具清單是空的**（只讀，不能改報告），
只看報告與各工具結果的唯讀快照（`CreditReport.reviewer_view()`），看不到撰寫 Agent 的對話與推理。
模型回覆格式不合時，退回規則產生的題目（`credit.reviewer.rule_questions`）並標 source=rules。"""
from __future__ import annotations

import json

from ..bank.store import BankError
from ..credit import workbench as cw
from .registry import Tool, ToolContext

REVIEWER_TOOLS: tuple = ()   # 審查員可用的工具：沒有（T-HN-048）


def run_review(r, store) -> dict:
    from ..credit.reviewer import parse_llm_questions, rule_questions
    from ..llm.gateway import get_gateway
    from ..llm.types import LLMError
    from ..workflows.credit_memo.reviewer_prompt import reviewer_prompt
    view = r.reviewer_view()
    limits = store.policy.get("review_questions", {"min": 3, "max": 8})
    source, model, fallback = "llm", "", ""
    try:
        resp = get_gateway().complete(reviewer_prompt(limits), [{"role": "user", "content": json.dumps(view, ensure_ascii=False)}],
                                      list(REVIEWER_TOOLS))
        model = f"{resp.provider} / {resp.model}"
        questions = parse_llm_questions(resp.text)
    except (LLMError, ValueError, json.JSONDecodeError) as exc:
        questions, source, fallback = rule_questions(view, store.policy), "rules", f"模型審查沒有完成（{exc}），改用規則產生的題目"
    old = {q["question"]: q for q in r.review_questions}
    for q in questions:
        prev = old.get(q["question"])
        q["answer"] = prev.get("answer") if prev else None
        q["answered_at"] = prev.get("answered_at") if prev else None
    r.review_questions = questions
    r.review_runs += 1
    return {"status": "reviewed", "run": r.review_runs, "source": source, "model": model, "fallback": fallback,
            "questions": questions, "high_count": sum(1 for q in questions if q["severity"] == "high")}


def handler(args: dict, ctx: ToolContext) -> dict:
    store, case, _ = cw.case_info(ctx)
    r = cw.report(ctx)
    cw.require_editable(r)
    check = r.latest_check
    if not check:
        raise BankError("先跑 check_credit_compliance；沒有 BLOCK 之後才請 AI 審查員審查")
    if check.get("block_count"):
        raise BankError("合規檢查還有 BLOCK：先修正，再請 AI 審查員審查")
    result = run_review(r, store)
    result["next"] = "把題目摘要告訴 RM，請 RM 在「審查員提問」分頁逐題回覆；你不能替 RM 回答，也不能把題目標成已解決。"
    events = [{"type": "review_questions", "proposal_id": r.report_id, "questions": result["questions"]},
              cw.updated_event(r, ["c14_review"])]
    r.add_facts("request_ai_review", {"questions": result["questions"]})
    result["_events"] = events
    return result


def summarize(r: dict) -> str:
    return f"AI 審查員提出 {len(r['questions'])} 題（high {r['high_count']}）" + ("，規則產生" if r["source"] == "rules" else "")


TOOL = Tool(
    name="request_ai_review",
    description="請 AI 審查員（獨立角色、只讀）審查目前的授信報告，產出 3～8 個問題（嚴重度、對應段落、證據數字）。合規檢查沒有 BLOCK 後一定要呼叫。題目要由 RM 回覆，你不能替 RM 回答。",
    input_schema={"type": "object", "properties": {}},
    requires_confirmation=False, handler=handler, summarize=summarize,
)
