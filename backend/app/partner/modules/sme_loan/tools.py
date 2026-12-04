"""企業貸款模組的 Agent 工具。寫入動作只回 confirm，由使用者按確認。回傳 say（依指引 7.1，數字帶標記）。"""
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


INDUSTRIES = [x["label"] for x in store.policy()["industries"].values()]


@tool("save_fields", "把客戶說到的申貸條件填進表單（只填客戶明確提到的），由客戶按下一步確認",
      {"purpose": {"type": "string", "enum": ["working_capital", "capex", "startup", "green", "other"], "description": "買料發薪備貨＝working_capital；設備裝修＝capex；開業＝startup；節能＝green；客戶訊息以「其他：」開頭＝other"},
       "purpose_note": {"type": "string", "description": "purpose 為 other 時必填：「其他：」後客戶自行輸入的用途原文"},
       "amount": {"type": "integer", "description": "新台幣元"}, "industry": {"type": "string", "enum": INDUSTRIES, "description": "依客戶描述的營業項目選最接近的一項；沒提到就不要填"}, "years": {"type": "integer", "description": "營運年資（年）；客戶沒提到就不要填，也不要推算"}, "collateral": {"type": "boolean"}})
def _save(a):
    if not flow.drafting():
        raise ActionError("申請已送出，如需修改請預約行員回電。")
    service.save_answers(a, "ai")
    m = service.missing_fields()
    return {"say": service.next_prompt(), "data": {"missing": m}, "options": service.OPTIONS.get(m[0], []) if m else []}


@tool("render_panel", "在右側工作頁放互動元件。type 只能是 form、slider、checklist、calc_card、product_cards、health_lights、question_answer、doc_preview。"
      "form 要 props.fields；slider 要 bind（case.requested_amount 或 case.tenor_months）；doc_preview 要 props.code（D01／D07／D09）",
      {"spec": {"type": "object", "properties": {"panel_id": {"type": "string"}, "title": {"type": "string"}, "components": {"type": "array", "items": {
          "type": "object", "properties": {"type": {"type": "string", "enum": list(panels.WHITELIST)}, "id": {"type": "string"}, "props": {"type": "object"},
                                           "bind": {"type": "string"}}, "required": ["type"]}}}, "required": ["title", "components"]}}, ["spec"])
def _render(a):
    try:
        fo = flow.render(a.get("spec"))
    except (panels.SpecError, ActionError):
        fo = flow.show(flow.default_panel()) if flow.available(flow.default_panel()) else None  # 不合法就用這一步的預設面板
    return {"say": "內容已顯示於工作頁。", "data": {"panel": fo and fo["panel"]}, "focus": fo}


@tool("focus_field", "讓工作頁上某一格高亮，並查那一格或那個名詞的說明", {"question": {"type": "string"}}, ["question"])
def _focus(a):
    q = str(a.get("question") or "")
    for h in store.load("products/help.json")["items"]:
        if re.search(h["match"], q):
            out = {"say": h["text"], "data": {"key": h["key"]}}
            fo = h.get("focus")
            if fo and _open_for(fo[0]):
                out["focus"] = {"panel": fo[0], "component": fo[1], "field": fo[2]}
            return out
    raise ActionError("查無相關資料，請預約行員回電。")


def _open_for(panel: str) -> bool:
    """要高亮的格子在哪一頁：已經開著就用，可以開就打開。"""
    if flow.drafting():
        return panel == state.get()["at"]
    for p in state.get()["panels"]:
        if p["panel_id"] == panel:
            p["open"] = True
            return True
    return False


@tool("estimate", "試算某方案的月付金、保證成數、保證手續費、總成本", {"code": {"type": "string"}, "amount": {"type": "integer"}, "months": {"type": "integer"}})
def _est(a):
    s = state.get()
    rec = service.recommend()
    code = (a.get("code") or s["product_code"] or (rec[0]["code"] if rec else "")).upper()
    amt = a.get("amount") or s["requested_amount"]
    if not code or not amt:
        raise ActionError("請先完成申貸基本資料。")
    p = store.product(code)
    mon = a.get("months") or min(s["tenor_months"] or 12, p["tenor_months_max"] if p else 12)
    card, f = service.estimate_data(code, amt, mon)
    rows = dict(card["rows"])
    txt = f"申請金額 {f.m(f'est.{code}.amount')}、借款期間 {f.m(f'est.{code}.months')}，月付金約 {rows['月付金']}，總成本約 {rows['總成本']}"
    if "保證成數" in rows:
        txt += f"；信保保證成數 {rows['保證成數']}，保證手續費約 {rows['保證手續費']}"
    return {"say": txt + "。", "data": card, "facts": f}


@tool("get_product", "查方案內容", {"code": {"type": "string"}}, ["code"])
def _prod(a):
    p = store.product(str(a.get("code")).upper())
    if not p:
        raise ActionError("查無此方案，請預約行員回電。")
    f, c = fx.build(), p["code"]
    txt = present.summary(f, p)
    return {"say": f"{p['name']}（{c}）：{txt}額度上限 {f.m(f'prd.{c}.amount')}，期限上限 {f.m(f'prd.{c}.tenor')}，年利率 {f.m(f'prd.{c}.rate_lo')}～{f.m(f'prd.{c}.rate_hi')}。", "facts": f}


@tool("list_documents", "列出待補與需更新的文件、取得管道")
def _docs(a):
    if not state.get()["product_code"]:
        raise ActionError("請先選擇方案。")
    left = [i for i in service.checklist()["items"] if i["status"] != "received"]
    fo = flow.show("docs") if flow.available("docs") else None
    return {"say": "應備文件均已備妥。" if not left else "\n".join(f"・{i['todo']}" for i in left), "focus": fo}


@tool("health_check", "看初步徵信評估結果：待確認項目、數據、待補文件")
def _health(a):
    s = state.get()
    fo = flow.show("health") if flow.available("health") else None
    if not s["consent"]:
        return {"say": "請於工作頁按「同意查詢聯徵並開始初步徵信評估」。" if fo else "請先完成應備文件，再進行初步徵信評估。", "focus": fo}
    f = fx.build()
    iss = present.issues(f)[:3]
    return {"say": "\n".join(f"【待確認】{i['title']}：{i['data']}" for i in iss) or "檢核項目均為正常。", "data": [{k: i[k] for k in ("title", "data", "need")} for i in iss], "facts": f, "focus": fo}


@tool("status", "查目前進度與下一步")
def _status(a):
    s = state.get()
    if s["stage"] == "submitted":
        cur = next((n for n in s["progress"] if n["status"] != "done"), None)
        if not cur:
            return {"say": "申請流程已全部完成。"}
        b = cur.get("blocker")
        return {"say": f"目前進度為「{cur['label']}」，待確認事項：{b['text']}。" if b else f"目前進度為「{cur['label']}」。"}
    return {"say": f"目前步驟為「{flow.TITLE[s['at']]}」，請於工作頁完成後按「{'送出申請' if s['at'] == 'submit' else '下一步'}」。"}


@tool("set_terms", "調整申請金額或借款期間（要使用者確認）", {"amount": {"type": "integer"}, "months": {"type": "integer"}})
def _terms(a):
    service.set_terms(a.get("amount"), a.get("months"), confirm=False)
    return {"say": "申請內容與目前設定相同。"}


@tool("submit_application", "送出申請（要使用者確認）")
def _submit(a):
    service.submit()
    return {"say": ""}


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
        except (ActionError, panels.SpecError) as exc:
            return {"say": str(exc), "error": True}
        except (KeyError, TypeError, ValueError, AttributeError):
            return {"say": "查無資料，請預約行員回電。", "error": True}


def snapshot() -> dict:
    """給模型看的現況（不含要算的數字）。"""
    s = state.get()
    d = {"階段": {"consult": "諮詢", "prepare": "備件", "submitted": "已送出"}[s["stage"]], "已填": s["answers"], "還沒填": [service.FIELD_LABEL[k] for k in service.missing_fields()],
         "目前步驟": flow.TITLE.get(s["at"], ""), "方案": s["product_code"], "已同意初步徵信評估": s["consent"], "另開面板": [p["spec"]["title"] for p in s["panels"] if p["open"]]}
    if s["product_code"]:
        d |= {"金額": wan(s["requested_amount"]), "借款期間": f"{s['tenor_months']} 個月"}
    return d


