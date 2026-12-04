"""企業開戶的 Agent 工具。回傳 say（依指引 7.1）；資料只寫進本模組狀態。"""
from __future__ import annotations

import json
import re
from typing import Callable

from ... import state
from ...llm.types import ToolSpec
from ...state import ActionError
from . import engine, flow, service

PROMPT = """
【企業開戶模組】
對象為企業負責人，稱謂使用「您」「貴公司」。
1. 對客戶一無所知，所有資料只來自客戶本次的回答；一次只詢問一項資料，已回答的不重複詢問。
2. 不得表示帳戶必定可開立；帳戶開立由本行人員核驗後辦理。
3. 不得提及洗錢、制裁、可疑交易或客戶風險等級；需補充資料時只說明文件名稱。
4. 實質受益人與應備文件只引用工具回傳的結果。
5. 客戶中途發問時以 answer_question 回答，不改變目前步驟與已填的值。
"""
TOOLS: dict[str, tuple[ToolSpec, Callable[[dict], dict]]] = {}


def tool(name: str, desc: str, props: dict | None = None, required: list[str] | None = None):
    def deco(fn):
        TOOLS[name] = (ToolSpec(name, desc, {"type": "object", "properties": props or {}, "required": required or []}), fn)
        return fn
    return deco


def _next() -> dict:
    q, opts = service.next_question()
    if q:
        return {"say": q, "options": opts}
    at = state.get()["at"]
    return {"say": "以下為您提供之公司資料，請確認內容是否正確。" if at == "company" else f"「{flow.TITLE.get(at, '')}」已填妥，請於工作頁確認後按「下一步」。"}


@tool("save_answer", "把客戶回答的開戶資料填進工作頁（只填客戶明確提到的）。欄位：" + "、".join(f"{k}={v[0]}" for k, v in service.FIELDS.items()),
      {"values": {"type": "object", "description": "欄位 key → 值；資本額為新台幣元；選項欄位只能用畫面上的選項文字"}}, ["values"])
def _save(a):
    if not flow.drafting():
        raise ActionError("已完成預約，如需修改請預約行員回電。")
    service.save(a.get("values") or {}, "ai")
    return _next()


@tool("set_shareholders", "填寫股東名冊（姓名、持股比例、是否自然人）",
      {"rows": {"type": "array", "items": {"type": "object", "properties": {"name": {"type": "string"}, "pct": {"type": "number"}, "natural": {"type": "boolean"}}}}}, ["rows"])
def _holders(a):
    if not flow.drafting():
        raise ActionError("已完成預約，如需修改請預約行員回電。")
    service.set_holders(a.get("rows") or [], "ai")
    f = flow.facts()
    u = service.ubo()
    head = f"依股東名冊，持股超過 25% 之實質受益人（對公司具最終控制權的自然人）如下：{flow._ubo_text(f)}。" if u["method"] == "ownership" \
        else f"持股均未超過 25%，以高階管理人員辨識：{flow._ubo_text(f)}。"
    return {"say": head + "請確認。", "facts": f}


@tool("answer_question", "回答客戶中途的問題（術語、規定、文件、這格怎麼填）；不改變目前步驟與已填的值", {"question": {"type": "string"}}, ["question"])
def _answer(a):
    q = str(a.get("question") or "")
    if re.search(r"文件|要準備|帶什麼|攜帶", q) and service.m()["f"].get("org"):
        names = [i["name"] for i in service.checklist()["items"]]
        return {"say": "應備文件：" + "、".join(names) + "。"}
    for it in json.loads((engine.BASE / "faq.json").read_text(encoding="utf-8"))["items"]:
        if re.search(it["match"], q):
            out = {"say": it["text"]}
            fo = it.get("focus")
            if fo and fo[0] == state.get()["at"] and flow.drafting():
                out["focus"] = {"panel": fo[0], "component": fo[1], "field": fo[2]}
            return out
    return {"say": "此部分將由本行人員協助說明，請預約行員回電。"}


@tool("status", "查目前步驟與下一步")
def _status(a):
    s = state.get()
    if s["stage"] == "submitted":
        cur = next((n for n in s["progress"] if n["status"] != "done"), None)
        return {"say": f"目前進度為「{cur['label']}」。" if cur else "開戶流程已全部完成。"}
    return _next()


@tool("book_callback", "預約行員回電")
def _callback(a):
    return {"say": "請選擇方便的時段，由行員回電說明。", "callback": True}


def run(name: str, args: dict) -> dict:
    t = TOOLS.get(name)
    if t is None:
        return {"say": "無法辦理此項服務，請預約行員回電。", "error": True}
    with state.LOCK:
        try:
            out = t[1](args or {})
            state.save()
            return out
        except state.NeedConfirm as n:
            return {"say": f"請確認{n.payload['title']}：{'、'.join(n.payload['lines'])}。", "confirm": n.payload}
        except ActionError as exc:
            return {"say": str(exc), "error": True}
        except (KeyError, TypeError, ValueError, AttributeError):
            return {"say": "查無資料，請預約行員回電。", "error": True}


def snapshot() -> dict:
    s, st = state.get(), service.m()
    return {"模組": "企業開戶", "目前步驟": flow.TITLE.get(s["at"], ""), "已填": st["f"], "股東名冊": st["holders"],
            "還沒填": [service.FIELDS[k][0] if k in service.FIELDS else "股東名冊" for k in service.missing(s["at"])] if s["at"] else []}
