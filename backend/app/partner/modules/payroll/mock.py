"""薪資轉帳的離線劇本（mock）。"""
from __future__ import annotations

import itertools
import json
import re

from ...llm.types import LLMResponse, ToolCall
from . import service

_ids = itertools.count(1)
ASK = re.compile(r"[？?]|什麼|為何|為什麼|如何|怎麼|嗎|要不要|需不需要|多久")


def _wan(t: str) -> int | None:
    m = re.search(r"(\d[\d,]*(?:\.\d+)?)\s*萬", t)
    return int(float(m.group(1).replace(",", "")) * 10000) if m else None


def extract(text: str, asking: str) -> dict:
    t = text.strip().rstrip("。.")
    v: dict = {}
    if re.search(r"已在本行|已經.*開戶|有.*(帳戶|開戶)|已開戶", t) and not re.search(r"沒有|尚未|還沒", t):
        v["has_account"] = "已在本行開戶"
    elif re.search(r"沒有.*帳戶|尚未|還沒.*開戶|沒開戶", t):
        v["has_account"] = "尚未開戶"
    elif asking == "has_account" and re.match(r"(是|有|對)", t):
        v["has_account"] = "已在本行開戶"
    m = re.search(r"(?<!\d)(\d{10,14})(?!\d)", t)
    if m:
        v["account_no"] = m.group(1)
    m = re.search(r"(?<!\d)(\d{8})(?!\d)", t)
    if m and "account_no" not in v:
        v["tax_id"] = m.group(1)
    m = re.search(r"(\d{1,2})\s*(?:日|號)", t)
    if m and (re.search(r"撥薪|發薪|每月", t) or asking in ("pay_day", "holiday")):
        v["pay_day"] = int(m.group(1))
    if re.search(r"提前", t):
        v["holiday"] = "提前"
    elif re.search(r"順延|延後", t):
        v["holiday"] = "順延"
    m = re.search(r"(\d+)\s*(?:個人|人|位)", t)
    if m:
        v["headcount"] = int(m.group(1))
    if _wan(t) and (re.search(r"總額|薪資|每月", t) or asking in ("headcount", "total")):
        v["total"] = _wan(t)
    if re.search(r"公司負擔|公司付|我們付", t):
        v["fee"] = "公司負擔"
    elif re.search(r"員工負擔|員工付", t):
        v["fee"] = "員工負擔"
    if asking == "memo" and len(t) <= 7:
        v["memo"] = t
    m = re.search(r"經辦(?:人員)?\s*(?:是|為|：|:)?\s*([\u4e00-\u9fff]{2,4}?)(?=$|[，,、。；;\s])", t)
    if m:
        v["maker"] = m.group(1)
    m = re.search(r"(?:放行主管|放行|主管)\s*(?:是|為|：|:)?\s*([\u4e00-\u9fff]{2,4}?)(?=$|[，,、。；;\s])", t)
    if m:
        v["approver"] = m.group(1)
    if re.search(r"團體開戶|到公司", t):
        v["onboard"] = "預約行員到公司辦理團體開戶"
    elif re.search(r"自行|線上", t):
        v["onboard"] = "員工自行線上開戶"
    opts = service.FIELDS.get(asking, (None, None, None))[2]
    if opts and t in opts:
        v[asking] = t
    return v


def pick(text: str) -> tuple[str, dict]:
    from ... import state
    at = state.get()["at"]
    miss = service.missing(at) if at else []
    asking = miss[0] if miss else ""
    if re.search(r"真人|回電|找行員|專員", text):
        return "book_callback", {}
    if ASK.search(text):
        if re.search(r"名單.*(結果|錯|問題)|檢核", text):
            return "roster_status", {}
        if re.search(r"進度|到哪|下一步", text):
            return "status", {}
        return "answer_question", {"question": text}
    v = extract(text, asking)
    v = {k: x for k, x in v.items() if k in service.STEP_FIELDS.get(at, [])} or ({k: x for k, x in v.items()} if at == "account" else {})
    if v:
        return "save_answer", {"values": v}
    if re.search(r"名單|檢核", text):
        return "roster_status", {}
    return "status", {}


def complete(system: str, messages: list, tools: list) -> LLMResponse:
    last = messages[-1]["content"]
    results = [b for b in last if b.get("type") == "tool_result"]
    if results:
        says = [json.loads(b["content"]).get("say", "") for b in results]
        t = "\n".join(s for s in says if s) or "查無相關資料，請預約行員回電。"
        return LLMResponse(content=[{"type": "text", "text": t}], text=t, provider="mock", model="mock-payroll")
    text = next((b["text"] for b in reversed(last) if b.get("type") == "text"), "")
    lines = text.splitlines()
    name, args = pick(lines[-1] if lines else "")
    call = ToolCall(id=f"mock-pr-{next(_ids)}", name=name, input=args)
    return LLMResponse(content=[{"type": "tool_use", "id": call.id, "name": name, "input": args}], text="", tool_calls=[call],
                       stop_reason="tool_use", provider="mock", model="mock-payroll")
