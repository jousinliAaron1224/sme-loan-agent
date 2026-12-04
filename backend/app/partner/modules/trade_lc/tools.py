"""進口開狀的 Agent 工具。日期、金額、一致性檢核只引用引擎結果。"""
from __future__ import annotations

import json
import re
from typing import Callable

from ... import state
from ...llm.types import ToolSpec
from ...state import ActionError
from . import engine, flow, service

PROMPT = """
【進口開狀模組】
對象為企業負責人或貿易經辦，稱謂使用「您」「貴公司」。
1. 對客戶一無所知，所有資料只來自客戶本次的回答；一次只詢問一項資料。
2. 日期、金額、一致性檢核只引用工具回傳結果；不得自行判斷單據是否相符。
3. 不得表示信用狀必定可開立；開狀額度屬授信，由本行授信人員審核。
4. 不提供貿易契約、關稅或法律意見；輸入規定僅引用工具回傳之檢核結果。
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
    bad = [c for c in service.checks() if not c["ok"]] if at in ("terms", "docs") else []
    if bad:
        return {"say": "條件一致性尚有待確認項目：" + "、".join(c["title"] for c in bad) + "。"}
    return {"say": f"「{flow.TITLE.get(at, '')}」已填妥，請於工作頁確認後按「下一步」。"}


@tool("save_answer", "把客戶回答的開狀資料填進工作頁（只填客戶明確提到的）。欄位：" + "、".join(f"{k}={v[0]}" for k, v in service.FIELDS.items()),
      {"values": {"type": "object", "description": "欄位 key → 值；日期用 YYYY-MM-DD；英文名稱照客戶提供；選項欄位只能用畫面上的選項文字"}}, ["values"])
def _save(a):
    if not flow.drafting():
        raise ActionError("已送出申請，如需修改請預約行員回電。")
    service.save(a.get("values") or {}, "ai")
    return _next()


@tool("check_terms", "查信用狀條件一致性結果（UCP 600）")
def _check(a):
    items = flow._lc_check({"props": {"mode": "rules"}}, flow.facts())["items"]
    if not items:
        return {"say": "請先填寫最後裝運日與有效期限。"}
    return {"say": "\n".join(f"【{'正常' if i['light'] == 'green' else '待確認'}】{i['title']}：{i['text']}" for i in items), "facts": flow.facts()}


@tool("answer_question", "回答客戶中途的問題；不改變目前步驟與已填的值", {"question": {"type": "string"}}, ["question"])
def _answer(a):
    q = str(a.get("question") or "")
    for it in json.loads((engine.BASE / "faq.json").read_text(encoding="utf-8"))["items"]:
        if re.search(it["match"], q, re.I):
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
        return {"say": f"目前進度為「{cur['label']}」。" if cur else "開狀流程已全部完成。"}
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
    s = state.get()
    return {"模組": "進口開狀", "目前步驟": flow.TITLE.get(s["at"], ""), "已填": service.m()["f"], "應提示單據": service.docs()}
