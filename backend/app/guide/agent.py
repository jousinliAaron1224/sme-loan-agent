"""官網 AI 小幫手的一輪對話（F-263～F-272）。

程式在 Agent 前後做、Agent 繞不過去：
  前：遮罩（F-269）→ 緊急規則（F-267，命中就先送 emergency_card，不經模型）
  中：工具結果由程式驗證——推薦的 id 必須在目錄裡、最多 2 個（鐵律 33）；釐清題數上限（F-263）
  後：每段要給客戶看的文字都過禁用語檢查（F-270）
用量上限（F-271）在 API 層先檢查。log 只記 conversation_id、輪數、工具、規則、推薦 id、耗時，不記原文（鐵律 36）。
"""
from __future__ import annotations

import json
import logging
import time
from typing import Any, Iterator

from ..config import load_settings
from ..llm.types import LLMError
from . import data, emergency, faq, llm, redline
from .masking import REMINDER, mask, mask_text
from .prompt import system_prompt
from .state import Conversation
from .tools import TOOL_SPECS

log = logging.getLogger("guide")
MAX_STEPS = 5
MAX_REASON = 40
MAX_SUMMARY = 80
CHUNK = 6
FALLBACK_TEXT = "問題我先問到這裡。您可以留言給行員，請專人依您的狀況幫您找合適的服務。"
Event = dict[str, Any]


def _deltas(text: str) -> Iterator[Event]:
    for i in range(0, len(text), CHUNK):
        yield {"type": "text_delta", "text": text[i:i + CHUNK]}


def _clip(text: str, n: int) -> str:
    text = (text or "").strip()
    return text if len(text) <= n else text[:n - 1] + "…"


def _log(conv: Conversation, **fields) -> None:
    log.info("guide %s", json.dumps({"conversation_id": conv.conversation_id, "turn": conv.turns, **fields},
                                    ensure_ascii=False))


def _tool_result(call_id: str, data_: Any, is_error: bool = False) -> dict:
    block = {"type": "tool_result", "tool_use_id": call_id, "content": json.dumps(data_, ensure_ascii=False)}
    if is_error:
        block["is_error"] = True
    return block


def _last_user_summary(conv: Conversation) -> str:
    texts = []
    for m in conv.messages:
        if m["role"] == "user":
            texts += [b.get("text", "") for b in m["content"] if b.get("type") == "text" and b.get("text")]
    return _clip("；".join(texts[-3:]), MAX_SUMMARY)


def _recommend(conv: Conversation, args: dict, out: list[Event], trace: dict) -> dict:
    ids = args.get("feature_ids") or []
    if isinstance(ids, str):
        ids = [ids]
    reasons = args.get("reasons") or []
    if isinstance(reasons, str):
        reasons = [reasons]
    one = args.get("reason") if isinstance(args.get("reason"), str) else ""
    cards, dropped = [], []
    for i, fid in enumerate(ids):
        f = data.feature(str(fid))
        if f is None:
            dropped.append(str(fid))
            continue
        if len(cards) >= 2:
            dropped.append(str(fid))
            continue
        reason = reasons[i] if i < len(reasons) and isinstance(reasons[i], str) else one
        reason, hit = redline.safe(_clip(reason or f["summary"], MAX_REASON))
        if hit:
            reason = f["summary"]
        cards.append({"id": f["id"], "name": f["name"], "segment": f["segment"], "summary": f["summary"],
                      "reason": reason, "route": f["route"], "status": f["status"]})
    if dropped:
        log.warning("guide %s", json.dumps({"conversation_id": conv.conversation_id, "turn": conv.turns,
                                            "event": "recommend_dropped", "dropped_ids": dropped}, ensure_ascii=False))
        trace.setdefault("dropped_ids", []).extend(dropped)
    if not cards:
        return {"error": "這些 id 不在功能目錄裡，請只用功能目錄的 id。", "dropped": dropped}
    summary = redline.safe(_clip(mask_text(args.get("summary") or "") or _last_user_summary(conv), MAX_SUMMARY))[0]
    out.append({"type": "feature_cards", "cards": cards, "summary": summary})
    trace.setdefault("recommended", []).extend(c["id"] for c in cards)
    conv.questions = 0
    return {"shown": [{"id": c["id"], "status": c["status"]} for c in cards],
            "note": "卡片已顯示；coming_soon 的要說明即將推出並提供留言"}


def _handoff(conv: Conversation, args: dict, out: list[Event]) -> dict:
    summary = redline.safe(_clip(mask_text(args.get("summary") or "") or _last_user_summary(conv), 300))[0]
    out.append({"type": "handoff_form", "summary": summary})
    conv.questions = 0
    return {"status": "form_shown", "note": "留言單已打開，客戶按確認才會送出"}


def _ask(conv: Conversation, args: dict, out: list[Event], max_q: int) -> tuple[dict, bool]:
    """回傳（工具結果, 是否被擋）。"""
    if conv.questions >= max_q:
        return {"error": f"這次需求已經問了 {max_q} 題，不能再問；請直接用 recommend_feature 推薦，或用 offer_handoff 建議留言。"}, True
    question = redline.safe(_clip(str(args.get("question") or ""), 120))[0]
    options = [_clip(str(o), 20) for o in (args.get("options") or []) if str(o).strip()][:4]
    if len(options) < 2:
        return {"error": "快速選項要 2～4 個"}, False
    if question in conv.asked:  # 第三份 4.6：同一題在同一段對話裡最多出現一次
        return {"error": "這題已經問過了，不要重複問；請照客戶的回答往下（推薦功能、回答問題或建議留言）。"}, False
    conv.asked.append(question)
    conv.questions += 1
    out.extend(_deltas(question))
    out.append({"type": "choices", "question": question, "options": options})
    return {"status": "shown", "note": "客戶的回答會在下一則訊息"}, False


def run_turn(conv: Conversation, message: str, page: str = "other") -> Iterator[Event]:
    settings = load_settings()
    started = time.monotonic()
    conv.turns += 1
    trace: dict[str, Any] = {"tools": []}
    masked, mask_hits = mask(message)
    card = emergency.check(masked)
    if card:
        yield card                                   # F-267：第一個事件，不經模型
        trace["emergency"] = card["rule_ids"]
    if mask_hits:
        trace["masked"] = mask_hits
        yield from _deltas(REMINDER + "\n")

    blocks = conv.pending_results + [{"type": "text", "text": masked}]
    conv.pending_results = []
    if conv.messages and conv.messages[-1]["role"] == "user":
        conv.messages[-1]["content"] = list(conv.messages[-1]["content"]) + blocks
    else:
        conv.messages.append({"role": "user", "content": blocks})

    gw = llm.get_guide_gateway()
    status, blocked_once, finished = "completed", False, False
    for _ in range(MAX_STEPS):
        system = system_prompt(page, settings.guide_max_questions, conv.questions,
                               card["rule_ids"] if card else [], bool(mask_hits))
        try:
            resp = gw.complete(system, conv.messages, TOOL_SPECS)
        except LLMError as exc:
            if gw is llm.mock_gateway():
                yield {"type": "error", "message": f"AI 小幫手暫時無法回覆：{exc}"}
                status, finished = "error", True
                break
            log.warning("guide 模型失敗，改用離線劇本：%s", type(exc).__name__)
            trace["fallback_mock"] = True
            gw = llm.mock_gateway()
            continue
        conv.messages.append({"role": "assistant", "content": resp.content})
        if resp.text and resp.text.strip():
            text, hits = redline.safe(resp.text.strip())
            if hits:
                trace.setdefault("redline", []).extend(hits)
            yield from _deltas(text + ("\n" if resp.tool_calls else ""))
        if not resp.tool_calls:
            finished = True
            break

        out: list[Event] = []
        results: list[dict] = []
        waiting = False          # 問了問題：這一輪結束，等客戶回答
        force_end = False
        for call in resp.tool_calls:
            trace["tools"].append(call.name)
            args = call.input if isinstance(call.input, dict) else {}
            is_error = False
            if call.name == "list_features":
                seg = args.get("segment")
                result: Any = {"features": [{k: f[k] for k in ("id", "name", "segment", "summary", "status")}
                                            for f in data.features() if not seg or f["segment"] == seg]}
            elif call.name == "search_public_faq":
                hits_ = faq.search(mask_text(str(args.get("query") or "")))
                result = {"results": hits_, "note": "只能照這些內容回答並附出處；沒有結果就說不確定並提供留言"}
                trace.setdefault("faq", []).extend(h["id"] for h in hits_)
                if hits_:
                    conv.questions = 0
            elif call.name == "recommend_feature":
                result = _recommend(conv, args, out, trace)
                is_error = "error" in result
            elif call.name == "offer_handoff":
                result = _handoff(conv, args, out)
            elif call.name == "ask_choice":
                result, blocked = _ask(conv, args, out, settings.guide_max_questions)
                is_error = "error" in result
                if blocked:
                    trace["question_blocked"] = True
                    force_end = blocked_once     # 第二次還硬要問 → 程式直接收尾
                    blocked_once = True
                elif not is_error:
                    waiting = True
            else:
                result, is_error = {"error": f"小幫手沒有工具 {call.name}"}, True
            results.append(_tool_result(call.id, result, is_error))
        yield from out
        if force_end:
            conv.pending_results = results
            yield from _deltas(FALLBACK_TEXT)
            yield {"type": "handoff_form", "summary": _last_user_summary(conv)}
            conv.questions = 0
            finished = True
            break
        if waiting:
            conv.pending_results = results       # 下一則客戶訊息開頭補上（對話歷史維持完整）
            finished = True
            break
        conv.messages.append({"role": "user", "content": results})
    if not finished:                              # 步數用完還沒結果：程式收尾（F-263 一定要走到一種結果）
        yield from _deltas(FALLBACK_TEXT)
        yield {"type": "handoff_form", "summary": _last_user_summary(conv)}
        conv.questions = 0
    _log(conv, status=status, ms=int((time.monotonic() - started) * 1000), **trace)
    left = max(0, settings.guide_max_turns - conv.turns)
    yield {"type": "done", "status": status, "turn": conv.turns, "remaining_turns": left,
           "turns_used": conv.turns, "turns_left": left}
