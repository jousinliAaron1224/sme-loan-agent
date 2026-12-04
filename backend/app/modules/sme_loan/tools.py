"""企業貸款模組的 Agent 工具。寫入動作只回 confirm，由使用者按確認。回傳 say（白話，數字帶標記）。"""
from __future__ import annotations

import re
from typing import Callable

from ... import panels, state
from ...engine import store
from ...engine.text import wan

from ...llm.types import ToolSpec
from ...state import ActionError
from . import facts as fx
from . import flow, present, service

TOOLS: dict[str, tuple[ToolSpec, Callable[[dict], dict]]] = {}


def tool(name: str, desc: str, props: dict | None = None, required: list[str] | None = None):
    def deco(fn):
        TOOLS[name] = (ToolSpec(name, desc, {"type": "object", "properties": props or {}, "required": required or []}), fn)
        return fn
    return deco


@tool("save_fields", "把企業主說到的申貸條件先填進表單（只填他真的說到的），等他按確認",
      {"purpose": {"type": "string", "enum": ["working_capital", "capex", "startup", "green"], "description": "買料發薪備貨＝working_capital；設備裝修＝capex；開業＝startup；節能＝green"},
       "amount": {"type": "integer", "description": "新台幣元"}, "industry": {"type": "string"}, "years": {"type": "integer"}, "collateral": {"type": "boolean"}})
def _save(a):
    service.save_answers(a, "ai")
    if state.get()["confirmed"] and not state.get()["product_code"]:
        flow.show("plans")
    return {"say": service.next_prompt() or "改好了。", "data": {"missing": service.missing_fields()}}


@tool("render_panel", "在右側工作頁放互動元件。type 只能是 form、slider、checklist、calc_card、product_cards、health_lights、question_answer、doc_preview。"
      "form 要 props.fields；slider 要 bind（case.requested_amount 或 case.tenor_months）；doc_preview 要 props.code（D01／D07／D09）",
      {"spec": {"type": "object", "properties": {"panel_id": {"type": "string"}, "title": {"type": "string"}, "components": {"type": "array", "items": {
          "type": "object", "properties": {"type": {"type": "string", "enum": list(panels.WHITELIST)}, "id": {"type": "string"}, "props": {"type": "object"},
                                           "bind": {"type": "string"}}, "required": ["type"]}}}, "required": ["title", "components"]}}, ["spec"])
def _render(a):
    try:
        spec = flow.validate(a.get("spec"))
        if not flow.allowed(spec):
            raise panels.SpecError("還不能用")
    except panels.SpecError:
        spec = flow.validate(flow.SPECS[flow.default_panel()])  # 不合法就用這一步的預設面板
    flow.push(spec)
    return {"say": "在右邊了。", "data": {"panel": spec["panel_id"], "title": spec["title"]}}


@tool("focus_field", "讓工作頁上某一格高亮，並查那一格或那個名詞的說明", {"question": {"type": "string"}}, ["question"])
def _focus(a):
    q = str(a.get("question") or "")
    for h in store.load("products/help.json")["items"]:
        if re.search(h["match"], q):
            out = {"say": h["text"], "data": {"key": h["key"]}}
            fo = h.get("focus")
            if fo and any(p["panel_id"] == fo[0] for p in state.get()["panels"]):
                for p in state.get()["panels"]:
                    if p["panel_id"] == fo[0]:
                        p["open"] = True
                out["focus"] = {"panel": fo[0], "component": fo[1], "field": fo[2]}
            return out
    raise ActionError("這個我查不到，可以預約行員回電。")


@tool("estimate", "試算某方案的月付金、保證成數、保證手續費、總成本", {"code": {"type": "string"}, "amount": {"type": "integer"}, "months": {"type": "integer"}})
def _est(a):
    s = state.get()
    rec = service.recommend()
    code = (a.get("code") or s["product_code"] or (rec[0]["code"] if rec else "")).upper()
    amt = a.get("amount") or s["requested_amount"]
    if not code or not amt:
        raise ActionError("先填好右邊的基本資料，我再算給你看。")
    p = store.product(code)
    mon = a.get("months") or min(s["tenor_months"] or 12, p["tenor_months_max"] if p else 12)
    card, f = service.estimate_data(code, amt, mon)
    rows = dict(card["rows"])
    txt = f"借 {f.m(f'est.{code}.amount')}、{f.m(f'est.{code}.months')}，每月約還 {rows['月付金']}"
    if "保證成數" in rows:
        txt += f"，信保保 {rows['保證成數']}，手續費約 {rows['保證手續費']}"
    return {"say": txt + "。", "data": card, "facts": f}


@tool("get_product", "查方案內容", {"code": {"type": "string"}}, ["code"])
def _prod(a):
    p = store.product(str(a.get("code")).upper())
    if not p:
        raise ActionError("查不到這個方案，可以預約行員回電。")
    f, c = fx.build(), p["code"]
    txt = present.summary(f, p)
    return {"say": f"{p['name']}（{c}）：{txt}最高 {f.m(f'prd.{c}.amount')}，最長 {f.m(f'prd.{c}.tenor')}，年利率 {f.m(f'prd.{c}.rate_lo')}～{f.m(f'prd.{c}.rate_hi')}。", "facts": f}


@tool("list_documents", "列出還缺什麼文件、去哪裡拿")
def _docs(a):
    if not state.get()["product_code"]:
        raise ActionError("先選方案，我再列出你要準備的文件。")
    flow.show("docs")
    left = [i for i in service.checklist()["items"] if i["status"] != "received"]
    return {"say": "文件都齊了。" if not left else "還差：\n" + "\n".join(f"・{i['todo']}" for i in left)}


@tool("health_check", "看體檢結果：行員可能會問什麼、建議先準備什麼")
def _health(a):
    s = state.get()
    if not s["product_code"]:
        raise ActionError("先選方案、備好文件，就能體檢。")
    flow.show("health")
    if not s["consent"]:
        return {"say": "按右邊的「同意查詢聯徵並開始體檢」，我就幫你檢查。"}
    f = fx.build()
    iss = present.issues(f)[:3]
    return {"say": "\n".join(f"・{i['title']}：{i['advice']}" for i in iss) or "沒有需要先準備的事。", "data": [{k: i[k] for k in ("title", "advice", "why")} for i in iss], "facts": f}


@tool("status", "查目前進度與下一步")
def _status(a):
    s = state.get()
    if s["stage"] == "submitted":
        cur = next((n for n in s["progress"] if n["status"] != "done"), None)
        if not cur:
            return {"say": "都完成了。"}
        b = cur.get("blocker")
        return {"say": f"卡在「{cur['label']}」：{b['text']}。" if b else f"現在在「{cur['label']}」。"}
    flow.show(flow.default_panel())
    return {"say": {"basic": "先填好右邊的基本資料。", "plans": "選一個方案。", "terms": "確認金額與期數。", "docs": "把文件備齊。", "health": "做完體檢就可以送出。", "qa": "先答照會問題。"}[flow.default_panel()]}


@tool("set_terms", "調整申請金額或期數（要使用者確認）", {"amount": {"type": "integer"}, "months": {"type": "integer"}})
def _terms(a):
    service.set_terms(a.get("amount"), a.get("months"), confirm=False)
    return {"say": "已經是這個條件了。"}


@tool("submit_application", "送出申請（要使用者確認）")
def _submit(a):
    service.submit()
    return {"say": ""}


@tool("book_callback", "找真人行員：打開預約回電")
def _callback(a):
    return {"say": "選一個方便的時段，行員會回電給你。", "callback": True}


def run(name: str, args: dict) -> dict:
    t = TOOLS.get(name)
    if t is None:
        return {"say": "這件事我做不到，可以預約行員回電。", "error": True}
    with state.LOCK:
        try:
            out = t[1](args or {})
            state.save()
            return out
        except state.NeedConfirm as n:
            return {"say": f"要「{n.payload['title']}：{'、'.join(n.payload['lines'])}」嗎？", "confirm": n.payload}
        except (ActionError, panels.SpecError) as exc:
            return {"say": str(exc), "error": True}
        except (KeyError, TypeError, ValueError, AttributeError):
            return {"say": "查不到，可以預約行員回電。", "error": True}


def snapshot() -> dict:
    """給模型看的現況（不含要算的數字）。"""
    s = state.get()
    d = {"階段": {"consult": "諮詢", "prepare": "備件", "submitted": "已送出"}[s["stage"]], "已填": s["answers"], "還沒填": [service.FIELD_LABEL[k] for k in service.missing_fields()],
         "已確認": s["confirmed"], "方案": s["product_code"], "已同意體檢": s["consent"], "工作頁": [p["spec"]["title"] for p in s["panels"] if p["open"]]}
    if s["product_code"]:
        d |= {"金額": wan(s["requested_amount"]), "期數": f"{s['tenor_months']} 個月"}
    return d


