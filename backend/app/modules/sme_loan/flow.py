"""企業貸款的工作頁：步驟清單、步驟外的面板、元件資料（hydrate）、元件事件。
在工作頁上改內容只更新工作頁，不產生對話；按「下一步」才新增一則訊息（F-42 互動節奏）。"""
from __future__ import annotations

from ... import panels, state
from ...engine import guarantee, store
from ...engine.products import conditions
from ...evidence import Facts
from .. import registry
from . import facts as fx
from . import forms, present, service
from .const import CID

MODULE = "sme-loan"
STEPS = registry.steps(MODULE)
IDS = [k for k, _ in STEPS]
TITLE = dict(STEPS)
COMPONENTS = {
    "basic": [{"type": "form", "id": "basic", "props": {"fields": service.FIELDS}}],
    "plans": [{"type": "product_cards", "id": "cards"}],
    "terms": [{"type": "slider", "id": "amount", "bind": "case.requested_amount"}, {"type": "slider", "id": "months", "bind": "case.tenor_months"}, {"type": "calc_card", "id": "calc"}],
    "docs": [{"type": "checklist", "id": "docs"}],
    "health": [{"type": "health_lights", "id": "health"}],
    "submit": [{"type": "doc_preview", "id": "D01", "props": {"code": "D01"}}],
}
SPECS = {k: {"panel_id": k, "title": TITLE[k], "components": COMPONENTS[k]} for k in IDS} | {
    "qa": {"panel_id": "qa", "title": "照會準備", "components": [{"type": "question_answer", "id": "qa"}]},
    "D01": {"panel_id": "form-D01", "title": "授信申請書", "components": [{"type": "doc_preview", "id": "D01", "props": {"code": "D01"}}]},
    "D07": {"panel_id": "form-D07", "title": "同一關係人資料表", "components": [{"type": "doc_preview", "id": "D07", "props": {"code": "D07"}}]},
    "D09": {"panel_id": "form-D09", "title": "信用保證申請書", "components": [{"type": "doc_preview", "id": "D09", "props": {"code": "D09"}}]},
}
NEED = {"form": "basic", "slider": "terms", "calc_card": "terms", "checklist": "docs", "product_cards": "plans", "health_lights": "health",
        "question_answer": "qa", "doc_preview": "doc"}


def validate(spec) -> dict:
    return panels.validate(spec, set(service.FIELDS), set(forms.FORMS))


def drafting() -> bool:
    """送出前：畫面是步驟清單；送出後：畫面是進度軸。"""
    s = state.get()
    return bool(s["module"]) and s["stage"] != "submitted"


# ---------- 步驟 ----------
def inputs(step: str) -> list:
    """這一步的結果取決於哪些值；和確認當時不同就要重新確認。"""
    s = state.get()
    a = s["answers"]
    base = [a.get("purpose"), s["requested_amount"], a.get("years"), a.get("collateral")]
    term = [s["product_code"], s["requested_amount"], s["tenor_months"]]
    file = lambda *cs: [[c, (s["docs"].get(c) or {}).get("file")] for c in cs]
    if step == "basic":
        return base + [a.get("industry")]
    if step == "plans":
        return base + [s["product_code"]]
    if step == "terms":
        return term + [a.get("purpose")]
    if step == "docs":
        return term + file(*sorted(s["docs"]))
    return term + [a.get("purpose"), s["consent"]] + file("D04", "D05")


def status(step: str) -> str:
    """done／stale（需重新確認）／todo。"""
    signed = state.get()["signed"]
    if step not in signed:
        return "todo"
    return "done" if signed[step] == inputs(step) else "stale"


def frontier() -> str:
    return next((k for k in IDS if status(k) != "done"), IDS[-1])


def reachable(step: str) -> bool:
    return step in IDS and (status(step) == "done" or step == frontier())


def sign(step: str) -> None:
    state.get()["signed"][step] = inputs(step)


def goto(step: str) -> None:
    if not drafting() or not reachable(step):
        raise state.ActionError("此步驟尚未開放")
    state.get()["at"] = step


def can_next(step: str) -> bool:
    s = state.get()
    if step == "basic":
        return not service.missing_fields()
    if step == "plans":
        return bool(s["product_code"]) and any(r["code"] == s["product_code"] for r in service.recommend())
    if step == "docs":
        return not service.checklist()["missing"]
    if step == "health":
        return s["consent"]
    return True


def next_step() -> None:
    """確認目前步驟，對話新增一則總結並帶出下一步。"""
    s = state.get()
    if not drafting():
        raise state.ActionError("申請已送出")
    step = s["at"]
    if step == "submit":
        raise state.ActionError("請確認後送出申請")
    if not can_next(step):
        raise state.ActionError({"basic": "請完成申貸基本資料", "plans": "請選擇欲申請之方案", "docs": "應備文件尚未備妥", "health": "請先同意查詢聯徵並進行體檢"}[step])
    if step == "basic":
        if not service.recommend():
            service.say("目前條件查無符合之方案，請調整申貸基本資料或預約行員回電。")
            return
        if s["product_code"] and not any(r["code"] == s["product_code"] for r in service.recommend()):
            s["product_code"] = None
    sign(step)
    state.audit(service.OWNER, f"完成步驟：{TITLE[step]}")
    s["at"] = frontier()
    service.say(service.recap(step, s["at"]), step=step)


def back() -> None:
    s = state.get()
    i = IDS.index(s["at"]) if drafting() else 0
    if i == 0:
        raise state.ActionError("目前為第一步")
    s["at"] = IDS[i - 1]
    state.audit(service.OWNER, f"回上一步：{TITLE[s['at']]}")


def summary(step: str, f: Facts) -> str:
    s = state.get()
    if step == "basic":
        return f"{service.short_purpose()}・{f.m('in.amount')}" if not service.missing_fields() else ""
    if step == "plans":
        return f"{store.product(s['product_code'])['name']} {s['product_code']}" if s["product_code"] else ""
    if step == "terms":
        return f"{f.m('in.amount')}・{f.m('in.months')}" if s["tenor_months"] else ""
    if step == "docs":
        cl = service.checklist() if s["product_code"] else None
        return f"{cl['received']}／{cl['total']} 份" if cl else ""
    if step == "health" and s["consent"]:
        n = [i["light"] for i in present.health(f)["issues"]]
        return f"待確認 {n.count('yellow')} 項・正常 {n.count('green')} 項"
    return ""


def steps(f: Facts) -> list[dict]:
    if not drafting():
        return []
    s, fr = state.get(), frontier()
    if not reachable(s["at"]):  # 前面的步驟變了，先回到要重新確認的那一步
        s["at"] = fr
    out = []
    for i, (k, title) in enumerate(STEPS):
        st = status(k)
        view = "current" if k == s["at"] else st if st != "todo" else "ready" if k == fr else "locked"
        item = {"panel_id": k, "no": i + 1, "title": title, "status": view, "open": k == s["at"], "can_open": reachable(k),
                "summary": summary(k, f) if st != "todo" and k != s["at"] else "", "can_back": i > 0, "can_next": False, "components": []}
        if k == s["at"]:
            item["can_next"] = can_next(k)
            item["components"] = [{**c, "data": hydrate(c, f)} for c in validate(SPECS[k])["components"]]
        out.append(item)
    return out


# ---------- 步驟外的面板（送出後補件、調整、照會；或對話中要看的表單） ----------
def available(name: str) -> bool:
    s = state.get()
    if name in IDS:
        return name != "submit" and bool(s["module"]) and (reachable(name) if drafting() else True)
    if name == "qa":
        return bool(s.get("qa_keys"))
    return bool(s["product_code"])


def show(name: str) -> dict:
    """打開某一頁；回 focus（讓畫面捲過去）。"""
    if not available(name):
        raise state.ActionError("此步驟尚未開放")
    if drafting() and name in IDS:
        goto(name)
    else:
        push(SPECS[name])
    return {"panel": SPECS[name]["panel_id"], "component": "", "field": ""}


def push(spec: dict) -> None:
    panels.push(state.get()["panels"], validate(spec), state.now())


def collapse() -> None:
    state.get()["panels"] = []


def default_panel() -> str:
    s = state.get()
    if drafting():
        return s["at"]
    return "qa" if s.get("qa_keys") else "docs"


def allowed(spec: dict) -> bool:
    """這些元件現在能不能用（例如還沒到試算就不能有試算）。"""
    return all(available(NEED[c["type"]]) for c in spec["components"])


def render(spec: dict) -> dict:
    """模型給的 spec：屬於某個步驟就打開那一步，其他的另開面板。"""
    spec = validate(spec)
    if not allowed(spec):
        raise panels.SpecError("還不能用")
    need = {NEED[c["type"]] for c in spec["components"]}
    if drafting() and len(need) == 1 and (k := need.pop()) in IDS:
        return show(k)
    push(spec)
    return {"panel": spec["panel_id"], "component": "", "field": ""}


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
            fld |= {"kind": "choice", "options": [{"label": "無", "value": False}, {"label": "有", "value": True}]}
        elif k == "industry":
            fld |= {"kind": "select", "options": [{"label": x["label"], "value": x["label"]} for x in store.policy()["industries"].values()]}
        else:
            fld |= {"kind": "number", "scale": 10000 if k == "amount" else 1, "unit": "萬元" if k == "amount" else "年"}
        out.append(fld)
    return {"fields": out, "locked": not drafting()}


def _product_cards(c, f):
    s = state.get()
    out = []
    for r in service.recommend():
        p, code = store.product(r["code"]), r["code"]
        g = p["sme_guarantee"]
        card = service.calc_card(f, code, r["estimate"])
        out.append({"code": code, "name": p["name"], "summary": present.summary(f, p),
                    "nums": [["年利率", card["rate"]], ["額度上限", f.m(f"prd.{code}.amount")], ["期限上限", f.m(f"prd.{code}.tenor")], ["信保保證成數", f.m(f"prd.{code}.ratio") if g["required"] else "不適用"]],
                    "more": [card["rows"][0]],
                    "conditions": conditions(p), "why": present.why_fit(f, p), "selected": s["product_code"] == code})
    return {"cards": out, "locked": not drafting()}


def _slider(c, f):
    s = state.get()
    p = store.product(s["product_code"])
    lock = not service.editable()
    if c["bind"] == "case.requested_amount":
        marks = []
        if s["consent"] and "n.limit" in f.d and 0 < f["n.limit"] < p["amount_max"]:
            marks = [{"value": f["n.limit"], "text": f"參考額度 {f.m('n.limit')}"}]
        return {"key": "amount", "label": "申請金額", "min": 100_000, "max": p["amount_max"], "step": 100_000, "value": s["requested_amount"], "unit": "萬元", "scale": 10000,
                "marks": marks, "locked": lock}
    opts = [m for m in (6, 12, 18, 24, 30, 36, 48, 60, 72, 84) if m <= p["tenor_months_max"]]
    return {"key": "months", "label": "借款期間", "min": opts[0], "max": opts[-1], "step": 6, "value": s["tenor_months"], "unit": "個月", "scale": 1, "marks": [], "locked": lock}


def _calc_card(c, f):
    s = state.get()
    p = store.product(s["product_code"])
    e = guarantee.estimate(p, s["requested_amount"], s["tenor_months"])
    return service.calc_card(f, p["code"], e) | {"code": p["code"], "name": p["name"]}


def _checklist(c, f):
    cl, s = service.checklist(), state.get()
    for i in cl["items"]:
        i["form"] = i["code"] in forms.FORMS
        i["source"] = source_of(i["code"], s["docs"].get(i["code"]))
    extras = [{"key": i["key"], "name": i["need"], "file": s["extra_docs"].get(i["key"])} for i in (present.issues(f) if s["consent"] else [])]
    return cl | {"editable": service.editable(), "fresh": not any(i["file"] for i in cl["items"]), "groups": ["記帳士或會計師", "公司自備", "銀行表格"], "extras": extras}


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
    st = {i["code"]: i["status"] for i in service.checklist()["items"]}
    out = {"consent": s["consent"], "can_check": st.get("D04") != "missing" and st.get("D05") != "missing", "editable": service.editable()}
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
def event(name: str, value: dict, confirm: bool) -> dict | None:
    """回 focus（要捲去哪裡）。"""
    s = state.get()
    if name == "toggle":
        for p in s["panels"]:
            if p["panel_id"] == value.get("panel"):
                p["open"] = not p["open"]
    elif name == "goto":
        goto(str(value.get("step")))
    elif name == "next":
        next_step()
    elif name == "back":
        back()
    elif name == "new_chat":
        service.new_conversation(confirm)
    elif name == "resume":
        state.resume(int(value.get("index") or 0))
        state.audit(service.OWNER, "開啟已送出的申請" if state.get()["stage"] == "submitted" else "繼續填寫申請")
    elif name == "field":
        service.save_answers({str(value.get("key")): value.get("value")})
    elif name == "select":
        service.select_product(str(value.get("code")))
    elif name == "terms":
        service.set_terms(value.get("amount"), value.get("months"))
    elif name == "load":
        service.load_documents(value.get("code"))
    elif name == "load_extra":
        service.load_extra(str(value.get("key")))
    elif name == "consent":
        service.give_consent()
    elif name == "submit":
        service.submit(confirm)
    elif name == "qa":
        service.answer_question(str(value.get("key")), str(value.get("text") or ""))
    elif name == "open":
        target = str(value.get("panel"))
        if target not in SPECS:
            raise state.ActionError("查無此頁")
        return show(target)
    else:
        raise state.ActionError("查無此動作")
    return None
