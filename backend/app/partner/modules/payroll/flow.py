"""薪資轉帳的工作頁：六個步驟（共用 partner/steps.py）、元件資料、事件、出處。"""
from __future__ import annotations

import sys

from ... import panels, state
from ... import steps as steps_
from ...evidence import Facts
from ...state import NeedConfirm
from .. import registry
from . import engine, forms, service
from .service import ID

_M = sys.modules[__name__]
STEPS = registry.steps(ID)
IDS = [k for k, _ in STEPS]
TITLE = dict(STEPS)
FINAL, FINAL_LABEL, FINAL_EVENT = "file", "送出開辦申請", "finish"
ACTOR = service.OWNER
SPECS = {
    "account": {"panel_id": "account", "title": TITLE["account"], "components": [{"type": "ba_form", "id": "account", "props": {"fields": service.STEP_FIELDS["account"]}}]},
    "roster": {"panel_id": "roster", "title": TITLE["roster"], "components": [{"type": "roster_table", "id": "roster", "props": {"mode": "edit"}}]},
    "check": {"panel_id": "check", "title": TITLE["check"], "components": [{"type": "roster_table", "id": "check", "props": {"mode": "check"}}]},
    "onboard": {"panel_id": "onboard", "title": TITLE["onboard"], "components": [{"type": "ba_form", "id": "onboard", "props": {"fields": ["onboard"]}}]},
    "contract": {"panel_id": "contract", "title": TITLE["contract"], "components": [{"type": "ba_form", "id": "contract", "props": {"fields": service.STEP_FIELDS["contract"]}},
                                                                                   {"type": "doc_preview", "id": "con", "props": {"code": "PR-CON"}}]},
    "file": {"panel_id": "file", "title": TITLE["file"], "components": [{"type": "payfile", "id": "file"}]},
}


def validate(spec) -> dict:
    return panels.validate(spec, set(service.FIELDS), set(forms.FORMS))


def drafting() -> bool:
    return steps_.drafting()


def inputs(step: str) -> list:
    st = service.m()
    f = st["f"]
    rows = [[r.get(k) for k in ("id_no", "bank", "branch", "account", "amount")] for r in st["rows"]]
    if step == "account":
        return [f.get(k) for k in service.STEP_FIELDS["account"]]
    if step == "roster":
        return [len(rows)]  # 上傳了幾筆；修正內容屬於「名單檢核」
    if step == "check":
        return rows
    if step == "onboard":
        return [service.check()["other"], f.get("onboard")]
    if step == "contract":
        return [f.get(k) for k in service.STEP_FIELDS["contract"]] + [f.get(k) for k in ("has_account", "account_no", "pay_day", "fee", "memo")]
    return rows


def status(step: str) -> str:
    return steps_.status(_M, step)


def frontier() -> str:
    return steps_.frontier(_M)


def can_next(step: str) -> bool:
    if step == "account":
        return not service.missing("account") and service.m()["f"].get("has_account") == "已在本行開戶"
    if step == "check":
        c = service.check()
        return bool(c["count"]) and c["ok"] == c["count"]
    return not service.missing(step)


def next_error(step: str) -> str:
    if step == "account" and service.m()["f"].get("has_account") == "尚未開戶":
        return "撥薪帳戶須為本行存款帳戶，請先辦理企業開戶"
    return {"account": "請完成撥薪帳戶與條件", "roster": "請上傳員工名單", "check": "員工名單尚有待確認項目", "onboard": "請選擇員工開戶方式",
            "contract": "請填寫經辦人員與放行主管"}[step]


def before_next(step: str) -> bool:
    return True


def recap(step: str, to: str) -> str:
    f = facts()
    q, _ = service.next_question()
    c = service.check() if service.m()["rows"] else None
    lead = {"roster": service.QUESTION["rows"], "check": "請確認名單檢核結果。", "onboard": "請安排員工開戶。", "contract": "請確認約定書與權限。",
            "file": "請確認首次撥薪檔。"}.get(to, "")
    head = {"account": "撥薪帳戶與條件已確認。", "onboard": "員工開戶安排已確認。", "contract": "約定書已確認。"}.get(step, "")
    if step == "roster" and c:
        head = f"已上傳員工名單 {c['count']} 人。"
    if step == "check" and c:
        head = f"名單檢核完成：{c['count']} 人全部正常，每月實發總額 {f.m('pr.total')}。"
    return head + (q or lead)


def say(text: str, step: str) -> None:
    service.say(text, step=step, options=service.next_question()[1])


def summary(step: str, f: Facts) -> str:
    st = service.m()
    v = st["f"]
    c = service.check() if st["rows"] else None
    if step == "account":
        return f"每月 {v.get('pay_day', '')} 日・{v.get('headcount', '')} 人"
    if step == "roster" and c:
        return f"{c['count']} 人"
    if step == "check" and c:
        return f"{c['count']} 人全部正常" if c["ok"] == c["count"] else f"待確認 {c['count'] - c['ok']} 列"
    if step == "onboard" and c:
        return f"需開戶 {c['other']} 人・{v.get('onboard', '')}" if c["other"] else "員工均已有本行帳戶"
    if step == "contract":
        return "已確認約定書"
    return ""


def steps(f: Facts) -> list[dict]:
    out = steps_.view(_M, f)
    for x in out:
        if x["panel_id"] == FINAL:
            x |= {"final": True, "final_label": FINAL_LABEL, "final_event": FINAL_EVENT, "can_next": frontier() == FINAL}
    return out


def facts() -> Facts:
    f = Facts()
    st = service.m()
    for k, v in st["f"].items():
        lb, kind, _ = service.FIELDS[k]
        unit, scale = service.UNIT.get(k, ("", 1))
        text = engine.mask_account(str(v)) if k == "account_no" else f"{v / scale:,.{1 if scale > 1 else 0}f} {unit}".strip() if kind == "number" else str(v)
        f.said(f"pr.{k}", v, text, lb)
    rows = st["rows"]
    for no, r in enumerate(rows, 1):
        f.said(f"pr.r.{no}", no, f"第 {no} 列", f"員工名單第 {no} 列",)
        f.d[f"pr.r.{no}"]["evidence"][0]["value"] = f"{engine.mask_name(r['name'])}　{engine.mask_id(r['id_no'])}　{r['bank']}-{engine.mask_account(r['account'])}　{r['amount'] / 10000:,.1f} 萬元"
        f.said(f"pr.a.{no}", r["amount"], f"{r['amount'] / 10000:,.1f} 萬元", f"員工名單第 {no} 列實發金額")
    if rows:
        total = sum(int(r["amount"]) for r in rows)
        f.calc("pr.total", total, f"{total / 10000:,.1f} 萬元", "每月實發總額", [f"pr.a.{no}" for no in range(1, len(rows) + 1)],
               " ＋ ".join(f.m(f"pr.a.{no}") for no in range(1, len(rows) + 1)))
        f.calc("pr.count", len(rows), f"{len(rows)} 筆", "總筆數", [f"pr.r.{no}" for no in range(1, len(rows) + 1)])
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
        unit, scale = service.UNIT.get(k, ("", 1))
        shown = engine.mask_account(v) if k == "account_no" and v and st["src"].get(k) != "user" else v
        out.append({"key": k, "label": lb, "mark": f.m(f"pr.{k}", lb) if v not in (None, "") else lb, "kind": kind, "value": shown,
                    "src": st["src"].get(k, "empty"), "options": opts or [], "unit": unit, "scale": scale})
    lines = []
    if c["id"] == "onboard" and st["rows"]:
        ch = service.check()
        lines = [f"本行帳戶 {ch['own']} 人；需開戶 {ch['other']} 人。"]
    return {"fields": out if c["id"] != "onboard" or service.check()["other"] else [], "consent": None, "locked": not drafting(), "lines": lines}


def _roster_table(c, f):
    st = service.m()
    ch = service.check()
    err = {r["no"]: r["errors"] for r in ch["rows"]}
    rows = [{"no": no, "emp_no": r["emp_no"], "name": engine.mask_name(r["name"]), "id_no": engine.mask_id(r["id_no"]), "bank": r["bank"], "branch": r["branch"],
             "account": engine.mask_account(r["account"]), "amount": f"{r['amount'] / 10000:,.1f}", "errors": err.get(no, [])} for no, r in enumerate(st["rows"], 1)]
    issues = []
    for i in ch["issues"]:
        nos = i["rows"]
        where = "、".join(f.m(f"pr.r.{n}", f"第 {n} 列") for n in nos[:-1]) + ("、" if len(nos) > 1 else "") + f.m(f"pr.r.{nos[-1]}", f"第 {nos[-1]} 列")
        who = f" {engine.mask_name(st['rows'][nos[0] - 1]['name'])}" if len(nos) == 1 else ""
        issues.append({"light": "yellow", "title": i["title"], "text": f"{where}{who}：{i['text']}。"})
    if st["rows"]:
        issues.append({"light": "green", "title": f"其餘 {ch['ok']} 列", "text": ""} if ch["ok"] < ch["count"] else
                      {"light": "green", "title": f"{ch['count']} 列全部正常", "text": f"每月實發總額 {f.m('pr.total')}。"})
    return {"mode": c["props"].get("mode", "edit"), "rows": rows, "issues": issues if c["props"].get("mode") == "check" else [],
            "loaded": bool(st["rows"]), "locked": not drafting()}


def _payfile(c, f):
    ch = service.check()
    st = service.m()
    try:
        lines = service.media()
        ok = True
    except ValueError:
        lines, ok = [], False
    enc = engine.media_format()["encoding"]
    preview = []
    for i, b in enumerate(lines):  # 預覽一律遮罩：明細只顯示序號、銀行、帳號末 4 碼與金額
        s = b.decode(enc)
        if s[0] == "D":
            r = st["rows"][i - 1]
            s = s[:14] + engine.mask_account(r["account"]).rjust(16) + s[30:43] + engine.mask_id(r["id_no"]) + s[53:]
        elif s[0] == "H":
            s = s[:9] + engine.mask_account(st["f"].get("account_no", "")).rjust(14) + s[23:]
        preview.append(s.rstrip())
    rows = [["總筆數", f.m("pr.count")], ["總金額", f.m("pr.total")]] if st["rows"] else []
    return {"rows": rows, "ok": ok and ch["count"] == len(lines) - 2, "preview": preview[:4] + (["…"] if len(preview) > 5 else []) + preview[-1:],
            "download": "/api/partner/payroll/media" if ok else ""}


def _doc_preview(c, f):
    return {"code": "PR-CON", "form": forms.contract(f), "needed": False, "done": False, "editable": False}


def views(f: Facts) -> list[dict]:
    out = []
    for p in state.get()["panels"]:
        sp = p["spec"]
        out.append({"panel_id": p["panel_id"], "title": sp["title"], "open": p["open"], "components": [{**c, "data": hydrate(c, f)} for c in sp["components"]] if p["open"] else []})
    return out


# ---------- 元件事件 ----------
def event(name: str, value: dict, confirm: bool) -> dict | None:
    s = state.get()
    if name == "goto":
        steps_.goto(_M, str(value.get("step")))
    elif name == "next":
        if s["at"] == "contract" and can_next("contract") and not confirm:
            c = service.m()["f"]
            raise NeedConfirm({"action": "next", "title": "確認約定書", "lines": [f"經辦人員：{c.get('maker')}", f"放行主管：{c.get('approver')}", f"媒體傳送方式：{c.get('channel')}"], "params": {}})
        if s["at"] == "contract":
            state.audit(service.OWNER, "確認薪資轉帳約定書")
        steps_.next_step(_M)
    elif name == "back":
        steps_.back(_M)
    elif name == "toggle":
        for p in s["panels"]:
            if p["panel_id"] == value.get("panel"):
                p["open"] = not p["open"]
    elif name == "new_chat":
        from .. import handlers
        handlers.new_conversation(confirm)
    elif name == "resume":
        state.resume(int(value.get("index") or 0))
    elif name == "field":
        service.save({str(value.get("key")): value.get("value")})
    elif name == "roster_upload":
        service.upload_roster()
    elif name == "roster_fix":
        service.fix_row(int(value.get("no") or 0), str(value.get("key")), value.get("value"))
    elif name == "finish":
        service.finish(confirm)
    elif name == "open":
        target = str(value.get("panel"))
        if target not in SPECS:
            raise state.ActionError("查無此頁")
        steps_.goto(_M, target)
        return {"panel": target, "component": "", "field": ""}
    else:
        raise state.ActionError("查無此動作")
    return None
