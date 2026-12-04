"""Agent 工具呼叫迴圈（共用）。模型決定用哪個工具；數字來自工具；輸出的數字對不到出處就改用工具的文字。"""
from __future__ import annotations

import json

from .. import state
from ..evidence import Facts, plain, plain_obj, used
from ..llm import guard
from ..llm.gateway import get_gateway, mock_gateway
from ..llm.types import LLMError
from ..modules.sme_loan import facts as loan_facts
from ..modules.sme_loan import tools as loan_tools
from .prompts import SYSTEM

MAX_STEPS = 5
MODULE_TOOLS = {"sme-loan": loan_tools}
FALLBACK = "查無相關資料，請預約行員回電。"
LABEL = {"save_fields": "填寫申貸條件", "render_panel": "開啟工作頁", "focus_field": "說明欄位", "estimate": "試算", "get_product": "查方案", "list_documents": "整理文件清單",
         "health_check": "體檢", "status": "查進度", "set_terms": "準備調整申請內容", "submit_application": "準備送出", "book_callback": "準備預約回電"}


def history(chat: list[dict], text: str) -> list[dict]:
    """最近的對話 → user/assistant 交替。"""
    msgs: list[dict] = []
    for m in chat[-12:]:
        role = "assistant" if m["who"] == "agent" else "user"
        if msgs and msgs[-1]["role"] == role:
            msgs[-1]["content"][0]["text"] += "\n" + plain(m["text"])
        else:
            msgs.append({"role": role, "content": [{"type": "text", "text": plain(m["text"])}]})
    while msgs and msgs[0]["role"] != "user":
        msgs.pop(0)
    if msgs and msgs[-1]["role"] == "user":
        msgs[-1]["content"][0]["text"] += "\n" + text
    else:
        msgs.append({"role": "user", "content": [{"type": "text", "text": text}]})
    return msgs


def _loop(gw, text: str, chat: list[dict]) -> dict:
    mod = MODULE_TOOLS[state.get()["module"]]
    with state.LOCK:
        snap = mod.snapshot()
    system = SYSTEM + "\n目前案件：" + json.dumps(snap, ensure_ascii=False)
    msgs = history(chat, text)
    known: list = [snap, [m["content"][0]["text"] for m in msgs]]
    specs = [t[0] for t in mod.TOOLS.values()]
    out: dict = {"confirm": None, "focus": None, "callback": False, "facts": None, "options": []}
    says: list[str] = []
    final = ""
    for _ in range(MAX_STEPS):
        r = gw.complete(system, msgs, specs)
        if not r.tool_calls:
            final = r.text
            break
        msgs.append({"role": "assistant", "content": r.content})
        blocks = []
        for c in r.tool_calls:
            if out["confirm"]:
                res = {"say": "", "error": True}  # 一次只處理一個待確認動作
            else:
                res = mod.run(c.name, c.input)
                with state.LOCK:
                    state.audit("AI 夥伴", LABEL.get(c.name, c.name), text[:60])
            if res.get("facts"):
                out["facts"] = res["facts"]
            if res.get("say"):
                says.append(res["say"])
            out["options"] = res.get("options") or out["options"]
            for k in ("confirm", "focus"):
                out[k] = res.get(k) or out[k]
            out["callback"] = out["callback"] or bool(res.get("callback"))
            seen = plain_obj({k: v for k, v in res.items() if k not in ("facts", "options", "focus")})
            known.append(seen)
            blocks.append({"type": "tool_result", "tool_use_id": c.id, "content": json.dumps(seen, ensure_ascii=False), **({"is_error": True} if res.get("error") else {})})
        msgs.append({"role": "user", "content": blocks})
        if out["confirm"]:
            final = says[-1]
            break
    with state.LOCK:
        out["text"], out["facts"] = _settle(gw, final, says, out["facts"], known)
    return out


def _settle(gw, final: str, says: list[str], facts: Facts | None, known) -> tuple[str, dict]:
    """把最後的文字加上出處；不合格就用工具自己的文字。"""
    if facts is None:
        facts = loan_facts.build()
    tool_text = says[-1] if says else FALLBACK
    if gw.is_mock or not final or plain(tool_text) == final:
        text = tool_text if says else (final or FALLBACK)
    else:
        prefer = set().union(*(used(s) for s in says)) if says else set()
        text, miss = facts.link(final, prefer)
        if miss or guard.check(final, known):
            text = tool_text
    ids = used(text)
    if ids - set(facts.d):  # 工具文字用的 fact 不在這份裡（例如還沒同意前），重建一份
        facts = loan_facts.build()
    return text, facts.public(ids)


def reply(text: str, chat: list[dict]) -> dict:
    try:
        return _loop(get_gateway(), text, chat)
    except LLMError:
        return _loop(mock_gateway(), text, chat)
