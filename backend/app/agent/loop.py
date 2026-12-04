"""Agent 主迴圈（F-03、F-06）。

一輪對話：模型回覆 → 有工具呼叫就執行 → 把結果給模型 → 直到模型給出最後回覆。
每一步都 yield 一個事件（dict），API 層把事件逐行串流給前端的步驟面板。

需要確認的工具（requires_confirmation=True）不在這裡執行：先存成 PendingAction、送出
confirmation_required 事件並結束這一輪；使用者按確認／取消後由 resume() 接著跑同一個迴圈。

事件種類：turn_start / thought / tool_call / tool_result / confirmation_required / message / error / done
"""
from __future__ import annotations

import json
import uuid
from typing import Any, Iterator

from ..bank.store import BankError, BankStore
from ..kb.citations import validate_citations
from ..llm.gateway import get_gateway
from ..llm.types import LLMError
from ..tools.registry import ToolContext, load_tools, tool_specs
from ..workflows import get_workflow
from .session import PendingAction, Session

MAX_STEPS = 8
Event = dict[str, Any]


def _json(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False)


def _generic_summary(result: dict) -> str:
    text = _json(result)
    return text if len(text) <= 120 else text[:117] + "…"


def _result_block(call_id: str, data: dict, is_error: bool = False, tool_name: str | None = None) -> dict:
    """給模型的 tool_result。工具有 render_for_model 時用它（例如知識庫包成 <documents>），否則用 JSON。"""
    tool = load_tools().get(tool_name or "")
    content = tool.render_for_model(data) if (tool and tool.render_for_model and not is_error) else _json(data)
    block = {"type": "tool_result", "tool_use_id": call_id, "content": content}
    if is_error:
        block["is_error"] = True
    return block


def _run_tool(name: str, args: dict, ctx: ToolContext) -> tuple[dict, bool, str]:
    """執行一個工具，回傳 (結果, 是否錯誤, 摘要)。"""
    tool = load_tools().get(name)
    if tool is None:
        return {"error": f"沒有這個工具：{name}"}, True, "沒有這個工具"
    try:
        result = tool.handler(args, ctx)
    except BankError as exc:
        return {"error": str(exc)}, True, str(exc)
    except Exception as exc:  # 工具程式錯誤也回給模型，不讓整輪掛掉
        return {"error": f"{type(exc).__name__}: {exc}"}, True, "工具執行錯誤"
    shown = {k: v for k, v in result.items() if k != "_events"} if isinstance(result, dict) else result
    summary = tool.summarize(shown) if tool.summarize else _generic_summary(shown)
    return result, False, summary


def _record_passages(session: Session, result: Any) -> None:
    """工具結果裡有知識庫段落時，記進這一輪的段落清單（引用檢查用）；流程 B 也記進建議書。"""
    if isinstance(result, dict) and isinstance(result.get("passages"), list):
        for p in result["passages"]:
            if isinstance(p, dict) and p.get("id"):
                session.turn_passages[p["id"]] = p
                if session.proposal is not None:
                    session.proposal.citations[p["id"]] = p


def _side_events(result: Any) -> list[Event]:
    """工具結果可以帶 _events（proposal_updated、compliance_result），拿出來另外送給前端，不給模型。"""
    if isinstance(result, dict):
        return list(result.pop("_events", []) or [])
    return []


def _message(session: Session, text: str) -> Event:
    return {"type": "message", "text": text, "citations": validate_citations(text, session.turn_passages)}


def _flush_results(session: Session) -> list[dict]:
    """依呼叫順序取出這一批 tool_result blocks，並清空暫存。"""
    blocks = [session.results[cid] for cid in session.call_order if cid in session.results]
    session.call_order, session.results, session.pending = [], {}, []
    return blocks


def run_turn(store: BankStore, session: Session, user_text: str) -> Iterator[Event]:
    """使用者送出一句話。"""
    session.turn_passages = {}
    leftover: list[dict] = []
    if any(p.status == "pending" for p in session.pending):
        # 還有沒確認的動作就問了新問題：視為取消，讓對話歷史保持完整
        for p in session.pending:
            if p.status == "pending":
                p.status = "cancelled"
                session.results[p.call_id] = _result_block(
                    p.call_id, {"status": "cancelled_by_user", "reason": "使用者沒有確認就改問其他問題"})
                yield {"type": "tool_result", "call_id": p.call_id, "tool": p.tool, "ok": False,
                       "summary": "沒有確認，視為取消", "result": None}
        leftover = _flush_results(session)
    blocks = leftover + [{"type": "text", "text": user_text}]
    if session.messages and session.messages[-1]["role"] == "user":
        # 上一輪中途出錯，最後一則還是 user：合併，維持 user/assistant 交替（Bedrock 要求）
        session.messages[-1]["content"] = list(session.messages[-1]["content"]) + blocks
    else:
        session.messages.append({"role": "user", "content": blocks})
    yield from _loop(store, session)


def resume(store: BankStore, session: Session, action_id: str, approve: bool,
           edits: dict | None = None) -> Iterator[Event]:
    """使用者在確認卡按了確認或取消。"""
    action = session.pending_action(action_id)
    if action is None:
        yield {"type": "error", "message": "這個動作已經處理過或不存在"}
        yield {"type": "done", "status": "error"}
        return
    ctx = ToolContext(store=store, customer_id=session.customer_id, session=session)
    if approve:
        action.status = "approved"
        args = {**action.input, "_confirmed_edits": edits} if edits else action.input  # F-31 核對卡改過的值
        result, is_error, summary = _run_tool(action.tool, args, ctx)
    else:
        action.status = "cancelled"
        result, is_error, summary = {"status": "cancelled_by_user", "reason": "使用者在確認卡按了取消，沒有執行"}, False, "使用者取消，沒有執行"
    extra = _side_events(result)
    _record_passages(session, result)
    session.results[action.call_id] = _result_block(action.call_id, result, is_error, action.tool)
    yield {"type": "tool_result", "call_id": action.call_id, "tool": action.tool, "ok": not is_error and approve,
           "summary": summary, "result": result, "decision": "approved" if approve else "cancelled"}
    yield from extra

    if any(p.status == "pending" for p in session.pending):
        yield {"type": "done", "status": "awaiting_confirmation"}
        return
    session.messages.append({"role": "user", "content": _flush_results(session)})
    yield from _loop(store, session)


def _loop(store: BankStore, session: Session) -> Iterator[Event]:
    gateway = get_gateway()
    ctx = ToolContext(store=store, customer_id=session.customer_id, session=session)
    workflow = get_workflow(session.workflow_id)
    allowed = set(workflow.tools)
    tools = {name: t for name, t in load_tools().items() if name in allowed}
    yield {"type": "turn_start", "provider": gateway.provider_name, "model": gateway.model}

    for _ in range(workflow.max_steps or MAX_STEPS):
        try:
            response = gateway.complete(workflow.system_prompt(store, session), session.messages,
                                        tool_specs(workflow.tools))
        except LLMError as exc:
            yield {"type": "error", "message": str(exc)}
            yield {"type": "done", "status": "error"}
            return
        session.messages.append({"role": "assistant", "content": response.content})

        for thought in response.thoughts:
            yield {"type": "thought", "text": thought}
        if not response.tool_calls:
            yield _message(session, response.text or "（沒有回覆內容）")
            yield {"type": "done", "status": "completed"}
            return
        if response.text:
            yield {"type": "thought", "text": response.text}

        session.call_order = [c.id for c in response.tool_calls]
        session.results, session.pending = {}, []
        for call in response.tool_calls:
            tool = tools.get(call.name)
            yield {"type": "tool_call", "call_id": call.id, "tool": call.name, "input": call.input,
                   "requires_confirmation": bool(tool and tool.requires_confirmation)}
            if tool is not None and tool.requires_confirmation:
                try:
                    card = tool.describe_action(call.input, ctx)  # type: ignore[misc]
                except BankError as exc:
                    session.results[call.id] = _result_block(call.id, {"error": str(exc)}, True)
                    yield {"type": "tool_result", "call_id": call.id, "tool": call.name, "ok": False,
                           "summary": str(exc), "result": {"error": str(exc)}}
                    continue
                action = PendingAction(action_id=uuid.uuid4().hex, call_id=call.id, tool=call.name,
                                       input=call.input, card=card)
                session.pending.append(action)
                yield {"type": "confirmation_required", "action_id": action.action_id, "call_id": call.id,
                       "tool": call.name, "input": call.input, "card": card}
                continue
            if tool is None:  # 不在這個流程的工具清單（F-19）：不執行
                result, is_error, summary = {"error": f"這個流程沒有工具 {call.name}"}, True, "這個流程沒有這個工具"
            else:
                result, is_error, summary = _run_tool(call.name, call.input, ctx)
            extra = _side_events(result)
            _record_passages(session, result)
            session.results[call.id] = _result_block(call.id, result, is_error, call.name)
            yield {"type": "tool_result", "call_id": call.id, "tool": call.name, "ok": not is_error,
                   "summary": summary, "result": result}
            yield from extra

        if session.pending:
            yield {"type": "done", "status": "awaiting_confirmation"}
            return
        session.messages.append({"role": "user", "content": _flush_results(session)})

    yield _message(session, "這個問題需要的步驟太多，我先停在這裡。可以把問題拆小一點再問我嗎？")
    yield {"type": "done", "status": "completed"}
