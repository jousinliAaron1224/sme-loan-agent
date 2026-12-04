"""企業開戶的工作頁：步驟內容（共用步驟清單 partner/steps.py 的模組介面）、元件資料、元件事件。"""
from __future__ import annotations

import sys

from ... import panels, state
from ... import steps as steps_
from ...config import DEMO_DATE
from ...engine.text import roc
from ...evidence import Facts
from .. import registry
from . import engine, forms, service
from .service import ID

_M = sys.modules[__name__]
STEPS = registry.steps(ID)
IDS = [k for k, _ in STEPS]
TITLE = dict(STEPS)
FINAL, FINAL_LABEL, FINAL_EVENT = "book", "確認預約", "book"
ACTOR = service.OWNER
SPECS = {
    "company": {"panel_id": "company", "title": TITLE["company"], "components": [{"type": "ba_form", "id": "company", "props": {"fields": service.STEP_FIELDS["company"]}}]},
    "ubo": {"panel_id": "ubo", "title": TITLE["ubo"], "components": [{"type": "ubo_table", "id": "ubo"}]},
    "purpose": {"panel_id": "purpose", "title": TITLE["purpose"], "components": [{"type": "ba_form", "id": "purpose", "props": {"fields": service.STEP_FIELDS["purpose"]}}]},
    "docs": {"panel_id": "docs", "title": TITLE["docs"], "components": [{"type": "checklist", "id": "docs"}]},
    "setup": {"panel_id": "setup", "title": TITLE["setup"], "components": [{"type": "ba_form", "id": "setup", "props": {"fields": service.STEP_FIELDS["setup"]}}]},
    "book": {"panel_id": "book", "title": TITLE["book"], "components": [{"type": "booking", "id": "book"}, {"type": "doc_preview", "id": "app", "props": {"code": "BA-APP"}}]},
}


def validate(spec) -> dict:
    return panels.validate(spec, set(service.FIELDS), set(forms.FORMS))


def drafting() -> bool:
    return steps_.drafting()


def inputs(step: str) -> list:
    st = service.m()
    f = st["f"]
    if step == "company":
        return [f.get(k) for k in service.STEP_FIELDS["company"]] + [st["consent"]]
    if step == "ubo":
        return [st["holders"], service.officers()]
    if step == "docs":
        cl = service.checklist()
        return [[i["code"], i["file"]] for i in cl["items"]]
    return [f.get(k) for k in service.STEP_FIELDS.get(step, [])]


def status(step: str) -> str:
    return steps_.status(_M, step)


def frontier() -> str:
    return steps_.frontier(_M)


def reachable(step: str) -> bool:
    return steps_.reachable(_M, step)


def can_next(step: str) -> bool:
    if step == "company":
        return not service.missing("company") and service.m()["consent"]
    if step == "ubo":
        return bool(service.m()["holders"]) and bool(service.ubo()["owners"])
    if step == "docs":
        return service.checklist()["complete"]
    return not service.missing(step)


def next_error(step: str) -> str:
    return {"company": "請完成公司基本資料並同意蒐集與使用個人資料", "ubo": "請填寫股東名冊", "purpose": "請完成開戶目的與往來資訊",
            "docs": "應備文件尚未備妥", "setup": "請完成帳戶與服務設定"}[step]


def before_next(step: str) -> bool:
    return True


def _ubo_text(f: Facts) -> str:
    u = service.ubo()
    if u["method"] == "ownership":
        parts = []
        for o in u["owners"]:
            hid = _hid(o["name"])
            parts.append(f"{o['name']}，持股 {f.m(hid) if hid else format(o['pct'], '.1f') + '%'}")
        return "；".join(parts)
    return "、".join(o["name"] for o in u["owners"])


def _hid(name: str) -> str | None:
    """股東名冊中這位股東那一列的 fact id（直接持股時）。"""
    return next((f"ba.h.{i}" for i, h in enumerate(service.m()["holders"]) if h["name"] == name), None)


def recap(step: str, to: str) -> str:
    f = facts()
    q, _ = service.next_question()
    lead = {"ubo": service.QUESTION["holders"], "purpose": service.QUESTION["purpose"], "docs": "請上傳應備文件。", "setup": "請設定帳戶與服務。",
            "book": "請選擇臨櫃面簽之分行、日期、時段與辦理人。"}.get(to, "")
    head = {"company": "公司基本資料已確認。", "purpose": "開戶目的與往來資訊已確認。", "setup": "帳戶與服務設定已確認。"}.get(step, "")
    if step == "ubo":
        u = service.ubo()
        head = f"已確認實質受益人 {len(u['owners'])} 位：{_ubo_text(f)}。" if u["method"] == "ownership" else f"持股均未超過 25%，以高階管理人員辨識：{_ubo_text(f)}。"
    if step == "docs":
        cl = service.checklist()
        head = f"應備文件 {cl['received']}／{cl['total']} 份已備妥。"
    return head + (q or lead)


def say(text: str, step: str) -> None:
    service.say(text, step=step, options=service.next_question()[1])


def next_step() -> None:
    steps_.next_step(_M)


def summary(step: str, f: Facts) -> str:
    st = service.m()
    v = st["f"]
    if step == "company":
        return f"{v.get('name', '')}・{v.get('org', '')}"
    if step == "ubo":
        u = service.ubo()
        return f"實質受益人 {len(u['owners'])} 位" if u["method"] == "ownership" else f"高階管理人員 {len(u['owners'])} 位"
    if step == "purpose":
        return f"{v.get('purpose', '')}・每月 {v.get('volume', '')}"
    if step == "docs":
        cl = service.checklist()
        return f"文件 {cl['received']}／{cl['total']} 已備妥"
    if step == "setup":
        return f"{v.get('account', '')}" + ("・企業網銀" if v.get("ebank") == "申請" else "")
    return ""


def steps(f: Facts) -> list[dict]:
    out = steps_.view(_M, f)
    for x in out:
        if x["panel_id"] == FINAL:
            x |= {"final": True, "final_label": FINAL_LABEL, "final_event": FINAL_EVENT, "can_next": can_book()}
    return out


def can_book() -> bool:
    b = service.m()["booking"]
    return frontier() == FINAL and all(b.get(k) for k in ("branch", "date", "time", "who"))


def facts() -> Facts:
    f = Facts()
    st = service.m()
    for k, v in st["f"].items():
        lb, kind, _ = service.FIELDS[k]
        f.said(f"ba.{k}", v, f"{v / 10000:,.0f} 萬元" if kind == "number" else roc(service.to_date(v)) if kind == "date" and service.to_date(v) else str(v), lb)
    for i, h in enumerate(st["holders"]):
        f.said(f"ba.h.{i}", h["pct"], f"{h['pct']:.1f}%", f"股東名冊：{h['name']} 持股比例")
    return f


# ---------- 元件資料 ----------
def hydrate(c: dict, f: Facts) -> dict:
    return globals()[f"_{c['type']}"](c, f)


def _ba_form(c, f):
    st = service.m()
    out = []
    for k in c["props"]["fields"]:
        lb, kind, opts = service.FIELDS[k]
        v = st["f"].get(k)
        out.append({"key": k, "label": lb, "mark": f.m(f"ba.{k}", lb) if v not in (None, "") else lb, "kind": kind, "value": v,
                    "src": st["src"].get(k, "empty"), "options": opts or [], "unit": "萬元" if kind == "number" else "",
                    **({"max": DEMO_DATE} if k == "founded" else {})})  # 設立日期不能選未來
    return {"fields": out, "consent": st["consent"] if c["id"] == "company" else None, "locked": not drafting()}


def _ubo_table(c, f):
    st, u = service.m(), service.ubo()
    rows = [{"name": h["name"], "pct": h["pct"], "mark": f.m(f"ba.h.{i}"), "natural": h["natural"]} for i, h in enumerate(st["holders"])]
    if not rows:
        result = ""
    elif u["method"] == "ownership":
        result = f"實質受益人：{_ubo_text(f)}"
    else:
        result = f"持股均未超過 25%，以高階管理人員辨識：{_ubo_text(f)}"
    return {"rows": rows, "result": result, "locked": not drafting()}


def _checklist(c, f):
    return service.checklist() | {"editable": drafting(), "groups": ["公司文件", "人員身分", "印鑑"], "extras": []}


def _booking(c, f):
    st, o = service.m(), service.slots()
    carry = [i["name"] for i in service.checklist()["items"]]
    return {"value": st["booking"], "branches": o["branches"], "dates": [{"value": d, "label": service.md(d)} for d in o["dates"]], "times": o["times"],
            "who": o["who"], "carry": carry, "locked": not drafting()}


def _doc_preview(c, f):
    return {"code": "BA-APP", "form": forms.application(f), "needed": False, "done": False, "editable": False}


def views(f: Facts) -> list[dict]:
    out = []
    for p in state.get()["panels"]:
        sp = p["spec"]
        out.append({"panel_id": p["panel_id"], "title": sp["title"], "open": p["open"], "components": [{**c, "data": hydrate(c, f)} for c in sp["components"]] if p["open"] else []})
    return out


# ---------- 元件事件 ----------
def event(name: str, value: dict, confirm: bool) -> dict | None:
    if name == "goto":
        steps_.goto(_M, str(value.get("step")))
    elif name == "next":
        steps_.next_step(_M)
    elif name == "back":
        steps_.back(_M)
    elif name == "toggle":
        for p in state.get()["panels"]:
            if p["panel_id"] == value.get("panel"):
                p["open"] = not p["open"]
    elif name == "new_chat":
        from .. import handlers
        handlers.new_conversation(confirm)
    elif name == "resume":
        state.resume(int(value.get("index") or 0))
    elif name == "field":
        service.save({str(value.get("key")): value.get("value")})
    elif name == "consent":
        service.consent()
    elif name == "holders":
        service.set_holders(value.get("rows") or [])
    elif name == "load":
        service.upload(str(value.get("code")))
    elif name == "booking":
        service.set_booking(str(value.get("key")), value.get("value"))
    elif name == "book":
        service.book(confirm)
    elif name == "open":
        target = str(value.get("panel"))
        if target not in SPECS:
            raise state.ActionError("查無此頁")
        steps_.goto(_M, target)
        return {"panel": target, "component": "", "field": ""}
    else:
        raise state.ActionError("查無此動作")
    return None
