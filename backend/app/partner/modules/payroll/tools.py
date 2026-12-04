"""薪資轉帳的 Agent 工具。名單檢核、筆數與金額只引用引擎結果；身分證字號與帳號一律遮罩。"""
from __future__ import annotations

import json
import re
from typing import Callable

from ... import state
from ...llm.types import ToolSpec
from ...state import ActionError
from . import engine, flow, service

PROMPT = """
【薪資轉帳模組】
對象為企業負責人或人資經辦，稱謂使用「您」「貴公司」。
1. 對客戶一無所知，所有資料只來自客戶本次的回答與上傳之名單；一次只詢問一項資料。
2. 員工身分證字號與帳號一律以遮罩形式呈現，不得完整複述。
3. 名單檢核、筆數與金額只引用工具回傳結果。
4. 不說明薪轉優惠內容與費率；費用以本行公告為準。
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
    return {"say": f"「{flow.TITLE.get(at, '')}」已填妥，請於工作頁確認後按「下一步」。"}


@tool("save_answer", "把客戶回答的薪轉資料填進工作頁（只填客戶明確提到的）。欄位：" + "、".join(f"{k}={v[0]}" for k, v in service.FIELDS.items()),
      {"values": {"type": "object", "description": "欄位 key → 值；每月薪資總額為新台幣元；選項欄位只能用畫面上的選項文字"}}, ["values"])
def _save(a):
    if not flow.drafting():
        raise ActionError("已送出開辦申請，如需修改請預約行員回電。")
    service.save(a.get("values") or {}, "ai")
    return _next()


@tool("roster_status", "查員工名單檢核結果（筆數、總金額、待確認項目；身分證與帳號已遮罩）")
def _roster(a):
    if not service.m()["rows"]:
        return {"say": service.QUESTION["rows"]}
    c = service.check()
    f = flow.facts()
    if c["ok"] == c["count"]:
        return {"say": f"名單 {c['count']} 人全部正常，每月實發總額 {f.m('pr.total')}。", "facts": f}
    items = "；".join(f"{i['title']}（{'、'.join(f'第 {n} 列' for n in i['rows'])}）" for i in c["issues"])
    return {"say": f"名單 {c['count']} 人，待確認：{items}。", "facts": f}


@tool("answer_question", "回答客戶中途的問題；不改變目前步驟與已填的值", {"question": {"type": "string"}}, ["question"])
def _answer(a):
    q = str(a.get("question") or "")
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
        return {"say": f"目前進度為「{cur['label']}」。" if cur else "薪資轉帳開辦已全部完成。"}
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
    f = {k: (engine.mask_account(v) if k == "account_no" else v) for k, v in st["f"].items()}
    c = service.check() if st["rows"] else None
    return {"模組": "薪資轉帳", "目前步驟": flow.TITLE.get(s["at"], ""), "已填": f,
            "名單": {"人數": c["count"], "正常": c["ok"], "待確認": [i["title"] for i in c["issues"]]} if c else "尚未上傳"}
