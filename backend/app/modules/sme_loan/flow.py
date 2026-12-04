"""企業貸款的工作頁：預設面板、元件資料（hydrate）、元件事件。"""
from __future__ import annotations

from ... import panels, state
from ...engine import store
from ...engine.products import conditions
from ...evidence import Facts
from . import facts as fx
from . import forms, present, service
from .const import CID

SPECS = {
    "basic": {"panel_id": "basic", "title": "申貸基本資料", "components": [{"type": "form", "id": "basic", "props": {"fields": service.FIELDS}}]},
    "plans": {"panel_id": "plans", "title": "適合的方案", "components": [{"type": "product_cards", "id": "cards"}]},
    "terms": {"panel_id": "terms", "title": "金額與期數", "components": [
        {"type": "slider", "id": "amount", "bind": "case.requested_amount"}, {"type": "slider", "id": "months", "bind": "case.tenor_months"}, {"type": "calc_card", "id": "calc"}]},
    "docs": {"panel_id": "docs", "title": "要準備的文件", "components": [{"type": "checklist", "id": "docs"}]},
    "health": {"panel_id": "health", "title": "送件前體檢", "components": [{"type": "health_lights", "id": "health"}]},
    "qa": {"panel_id": "qa", "title": "照會準備", "components": [{"type": "question_answer", "id": "qa"}]},
    "D01": {"panel_id": "form-D01", "title": "授信申請書", "components": [{"type": "doc_preview", "id": "D01", "props": {"code": "D01"}}]},
    "D07": {"panel_id": "form-D07", "title": "同一關係人資料表", "components": [{"type": "doc_preview", "id": "D07", "props": {"code": "D07"}}]},
    "D09": {"panel_id": "form-D09", "title": "信用保證申請書", "components": [{"type": "doc_preview", "id": "D09", "props": {"code": "D09"}}]},
}


def validate(spec) -> dict:
    return panels.validate(spec, set(service.FIELDS), set(forms.FORMS))


def available(name: str) -> bool:
    s = state.get()
    if name == "basic":
        return bool(s["module"])
    if name == "plans":
        return s["confirmed"]
    if name == "qa":
        return bool(s.get("qa_keys"))
    return bool(s["product_code"])


def show(name: str) -> None:
    push(SPECS[name])


def push(spec: dict) -> None:
    panels.push(state.get()["panels"], validate(spec), state.now())


def collapse() -> None:
    for p in state.get()["panels"]:
        p["open"] = False


def default_panel() -> str:
    s = state.get()
    if not s["product_code"]:
        return "plans" if s["confirmed"] else "basic"
    if s.get("qa_keys"):
        return "qa"
    if not s["docs"]:
        return "terms"
    return "docs" if service.checklist()["missing"] else "health"


def allowed(spec: dict) -> bool:
    """模型要的元件現在能不能用（例如還沒選方案就不能有試算）。"""
    need = {"form": "basic", "slider": "terms", "calc_card": "terms", "checklist": "docs", "product_cards": "plans", "health_lights": "health",
            "question_answer": "qa", "doc_preview": "docs"}
    return all(available(need[c["type"]]) for c in spec["components"])


# ---------- 元件資料 ----------
def hydrate(c: dict, f: Facts) -> dict:
    return globals()[f"_{c['type']}"](c, f)


def _form(c, f):
    s = state.get()
    out = []
    for k in c["props"]["fields"]:
        v = s["answers"].get(k)
        fld = {"key": k, "label": service.FIELD_LABEL[k], "value": v, "src": s["answer_src"].get(k, "empty")}
        if k == "purpose":
            fld |= {"kind": "choice", "options": [{"label": lb.split("（")[0], "value": kk} for kk, lb in store.purpose_labels().items()]}
        elif k == "collateral":
            fld |= {"kind": "choice", "options": [{"label": "沒有", "value": False}, {"label": "有", "value": True}]}
        elif k == "industry":
            fld |= {"kind": "select", "options": [{"label": x["label"], "value": x["label"]} for x in store.policy()["industries"].values()]}
        else:
            fld |= {"kind": "number", "scale": 10000 if k == "amount" else 1}
        out.append(fld)
    return {"fields": out, "locked": bool(s["product_code"]), "confirmed": s["confirmed"], "ready": not service.missing_fields()}


def _product_cards(c, f):
    s = state.get()
    out = []
    for r in service.recommend():
        p, code = store.product(r["code"]), r["code"]
        g = p["sme_guarantee"]
        card = service.calc_card(f, code, r["estimate"])
        out.append({"code": code, "name": p["name"], "summary": present.summary(f, p),
                    "nums": [["最高額度", f.m(f"prd.{code}.amount")], ["年利率", card["rate"]], ["信保", f.m(f"prd.{code}.ratio") if g["required"] else "不需要"], card["rows"][0]],
                    "conditions": conditions(p), "why": present.why_fit(f, p), "selected": s["product_code"] == code})
    return {"cards": out, "locked": s["stage"] == "submitted"}


def _slider(c, f):
    s = state.get()
    p = store.product(s["product_code"])
    lock = not service.editable()
    if c["bind"] == "case.requested_amount":
        marks = []
        if s["consent"] and "n.limit" in f.d and 0 < f["n.limit"] < p["amount_max"]:
            marks = [{"value": f["n.limit"], "text": f"建議 {f.m('n.limit')}以內"}]
        return {"key": "amount", "label": "申請金額", "min": 100_000, "max": p["amount_max"], "step": 100_000, "value": s["requested_amount"], "unit": "萬", "scale": 10000,
                "marks": marks, "locked": lock}
    opts = [m for m in (6, 12, 18, 24, 30, 36, 48, 60, 72, 84) if m <= p["tenor_months_max"]]
    return {"key": "months", "label": "期數", "min": opts[0], "max": opts[-1], "step": 6, "value": s["tenor_months"], "unit": "個月", "scale": 1, "marks": [], "locked": lock}


def _calc_card(c, f):
    from ...engine import guarantee
    s = state.get()
    p = store.product(s["product_code"])
    e = guarantee.estimate(p, s["requested_amount"], s["tenor_months"])
    return service.calc_card(f, p["code"], e) | {"code": p["code"], "name": p["name"], "next": not any(x["panel_id"] == "docs" for x in s["panels"])}


def _checklist(c, f):
    cl, s = service.checklist(), state.get()
    for i in cl["items"]:
        i["form"] = i["code"] in forms.FORMS
        i["source"] = source_of(i["code"], s["docs"].get(i["code"]))
    return cl | {"editable": service.editable(), "fresh": not any(i["file"] for i in cl["items"]), "groups": ["記帳士或會計師", "公司自備", "銀行表格"]}


def source_of(code: str, doc: dict | None) -> list[str]:
    """這份文件對應的憑證頁（點檔名可以看）。"""
    if not doc:
        return []
    from ...evidence import manifest
    ids = [k for k, d in manifest().items() if d["doc_code"] == code and d["customer_id"] == CID]
    if code == "D05":
        ids = [f"D05-{CID}-{p.replace('/', '-')}" for p in doc.get("periods", [])]
    return ids


def _health_lights(c, f):
    s = state.get()
    cl = service.checklist()
    st = {i["code"]: i["status"] for i in cl["items"]}
    out = {"consent": s["consent"], "can_check": st.get("D04") != "missing" and st.get("D05") != "missing", "missing": cl["missing"], "submitted": s["stage"] == "submitted"}
    return out | (present.health(f) if s["consent"] else {})


def _question_answer(c, f):
    return {"questions": service.questions(), "locked": service.qa_locked()}


def _doc_preview(c, f):
    code = c["props"]["code"]
    items = {i["code"]: i["status"] for i in service.checklist()["items"]}
    return {"code": code, "form": forms.FORMS[code](f), "needed": code in items, "done": items.get(code) == "received", "editable": service.editable()}


def views(f: Facts) -> list[dict]:
    out = []
    for p in state.get()["panels"]:
        sp = p["spec"]
        item = {"panel_id": p["panel_id"], "title": sp["title"], "open": p["open"], "components": []}
        if p["open"]:
            item["components"] = [{**c, "data": hydrate(c, f)} for c in sp["components"] if allowed({"components": [c]})]
        out.append(item)
    return out


# ---------- 元件事件 ----------
def event(name: str, value: dict, confirm: bool) -> None:
    s = state.get()
    if name == "toggle":
        for p in s["panels"]:
            if p["panel_id"] == value.get("panel"):
                p["open"] = not p["open"]
    elif name == "field":
        service.save_answers({str(value.get("key")): value.get("value")})
    elif name == "confirm_form":
        service.confirm_form()
    elif name == "select":
        service.select_product(str(value.get("code")))
    elif name == "terms":
        service.set_terms(value.get("amount"), value.get("months"))
    elif name == "next_docs":
        show("docs")
        n = service.checklist()["total"]
        service.say(f"要準備 {n} 份，銀行表格我填好了，你看過按確認就好。")
    elif name == "load":
        service.load_documents(value.get("code"))
    elif name == "consent":
        service.give_consent()
    elif name == "submit":
        service.submit(confirm)
    elif name == "qa":
        service.answer_question(str(value.get("key")), str(value.get("text") or ""))
    elif name == "open":
        target = str(value.get("panel"))
        if target not in SPECS or not available(target):
            raise state.ActionError("現在還不能開這一頁")
        show(target)
    else:
        raise state.ActionError("沒有這個動作")
