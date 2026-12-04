"""進口開狀的工作頁：六個步驟（共用 partner/steps.py）、元件資料、事件、出處。"""
from __future__ import annotations

import sys

from ... import panels, state
from ... import steps as steps_
from ...evidence import Facts
from .. import registry
from . import engine, forms, service
from .service import ID, md, money

_M = sys.modules[__name__]
STEPS = registry.steps(ID)
IDS = [k for k, _ in STEPS]
TITLE = dict(STEPS)
FINAL, FINAL_LABEL, FINAL_EVENT = "submit", "確認送出", "lc_submit"
ACTOR = service.OWNER
F = service.STEP_FIELDS
SPECS = {
    "deal": {"panel_id": "deal", "title": TITLE["deal"], "components": [{"type": "ba_form", "id": "deal", "props": {"fields": F["deal"]}}]},
    "import": {"panel_id": "import", "title": TITLE["import"], "components": [{"type": "ba_form", "id": "import", "props": {"fields": F["import"]}}, {"type": "lc_check", "id": "goods", "props": {"mode": "import"}}]},
    "terms": {"panel_id": "terms", "title": TITLE["terms"], "components": [{"type": "ba_form", "id": "terms", "props": {"fields": F["terms"]}}, {"type": "lc_check", "id": "rules", "props": {"mode": "rules"}}]},
    "docs": {"panel_id": "docs", "title": TITLE["docs"], "components": [{"type": "lc_check", "id": "docs", "props": {"mode": "docs"}}]},
    "limit": {"panel_id": "limit", "title": TITLE["limit"], "components": [{"type": "ba_form", "id": "limit", "props": {"fields": F["limit"]}}, {"type": "lc_check", "id": "calc", "props": {"mode": "calc"}}]},
    "submit": {"panel_id": "submit", "title": TITLE["submit"], "components": [{"type": "doc_preview", "id": "app", "props": {"code": "LC-APP"}}]},
}


def validate(spec) -> dict:
    return panels.validate(spec, set(service.FIELDS), set(forms.FORMS))


def drafting() -> bool:
    return steps_.drafting()


def inputs(step: str) -> list:
    f = service.m()["f"]
    if step == "docs":
        return [f.get("incoterm"), f.get("transport"), service.docs()]
    if step == "limit":
        return [f.get(k) for k in F["limit"]] + [f.get("currency"), f.get("amount")]
    return [f.get(k) for k in F.get(step, [])]


def status(step: str) -> str:
    return steps_.status(_M, step)


def frontier() -> str:
    return steps_.frontier(_M)


def _bad(keys: set[str]) -> list[dict]:
    return [c for c in service.checks() if not c["ok"] and c["key"] in keys]


def can_next(step: str) -> bool:
    if service.missing(step):
        return False
    if step == "terms":
        return not _bad({"ship_expiry", "presentation"})
    if step == "deal":
        return not _bad({"swift"})
    if step == "docs":
        return bool(service.docs()) and not _bad({"insurance"})
    return True


def next_error(step: str) -> str:
    if step == "terms" and _bad({"ship_expiry", "presentation"}):
        return "信用狀條件尚有待確認項目"
    if step == "docs" and _bad({"insurance"}):
        return "應提示單據與貿易條件不一致"
    return f"請完成「{TITLE[step]}」"


def before_next(step: str) -> bool:
    return True


def recap(step: str, to: str) -> str:
    f, v = facts(), service.m()["f"]
    q, _ = service.next_question()
    lead = {"import": "請確認輸入規定檢核結果。" if service.m()["f"].get("goods") else service.QUESTION["goods"], "terms": service.QUESTION["tenor"], "docs": "請確認應提示單據。", "limit": service.QUESTION["has_limit"],
            "submit": "請確認開發信用狀申請書後送出。"}.get(to, "")
    head = {"deal": "交易基本資料已確認。", "docs": f"應提示單據 {len(service.docs())} 項已確認。", "limit": "額度與保證金已確認。"}.get(step, "")
    if step == "import":
        g = service.goods_result()
        head = "輸入規定檢核完成：" + ("免證輸入。" if g and not g["license"] else "需輸入許可證，已列入待辦。" if g else "貨品分類號列待確認。")
    if step == "terms":
        pay = "即期付款" if v.get("tenor") == "即期" else f"遠期 {v.get('tenor_days')} 天付款"
        head = f"已確認信用狀條件：{pay}，最後裝運日 {f.m('lc.latest_ship')}，有效期限 {f.m('lc.expiry')}。"
    return head + (q or lead)


def say(text: str, step: str) -> None:
    service.say(text, step=step, options=service.next_question()[1])


def summary(step: str, f: Facts) -> str:
    v = service.m()["f"]
    if step == "deal":
        return f"{money(v['currency'], v['amount'])}・{v.get('incoterm', '')} {v.get('to_port', '')}".strip() if v.get("amount") else ""
    if step == "import":
        g = service.goods_result()
        return ("免證輸入" if not g["license"] else "需輸入許可證") if g else "分類待確認"
    if step == "terms":
        return f"{v.get('tenor', '')}・效期 {v.get('expiry', '')}"
    if step == "docs":
        return f"單據 {len(service.docs())} 項"
    if step == "limit" and v.get("amount"):
        return f"動用 {money(v['currency'], v['amount'])}・保證金 {engine.policy()['margin_ratio']:.0%}"
    return ""


def steps(f: Facts) -> list[dict]:
    out = steps_.view(_M, f)
    for x in out:
        if x["panel_id"] == FINAL:
            x |= {"final": True, "final_label": FINAL_LABEL, "final_event": FINAL_EVENT, "can_next": frontier() == FINAL}
    return out


def facts() -> Facts:
    f = Facts()
    v = service.m()["f"]
    for k, x in v.items():
        lb, kind, _ = service.FIELDS[k]
        if k == "amount" and v.get("currency"):
            text = money(v["currency"], x)
        elif kind == "date":
            text = md(x)
        elif k == "presentation":
            text = f"{x} 天"
        elif k == "tenor_days":
            text = f"{x} 天"
        else:
            text = str(x)
        f.said(f"lc.{k}", x, text, lb)
    if v.get("amount") and v.get("currency"):
        mg = engine.margin(v["currency"], v["amount"])
        cur = v["currency"]
        f.calc("lc.twd", mg["amount_twd"], f"{mg['amount_twd'] / 10000:,.1f} 萬元", "本次動用（新臺幣，示範匯率）", ["lc.amount"], f"{f.m('lc.amount')} × 示範匯率 {mg['fx']}")
        f.calc("lc.margin", mg["margin"], money(cur, mg["margin"]), "保證金", ["lc.amount"], f"{f.m('lc.amount')} × {mg['ratio']:.0%}")
        f.calc("lc.margin_twd", mg["margin_twd"], f"{mg['margin_twd'] / 10000:,.1f} 萬元", "保證金（新臺幣，示範匯率）", ["lc.margin"], f"{f.m('lc.margin')} × 示範匯率 {mg['fx']}")
        f.calc("lc.fee", mg["fee_twd"], f"{mg['fee_twd'] / 10000:,.1f} 萬元", "預估手續費", ["lc.twd"], f"{f.m('lc.twd')} × 示範費率 {engine.policy()['fee_rate']:.2%}")
    return f


# ---------- 元件資料 ----------
def hydrate(c: dict, f: Facts) -> dict:
    return globals()[f"_{c['type']}"](c, f)


def _ba_form(c, f):
    st = service.m()
    v = st["f"]
    out = []
    for k in c["props"]["fields"]:
        if k == "tenor_days" and v.get("tenor") != "遠期":
            continue
        lb, kind, opts = service.FIELDS[k]
        x = v.get(k)
        unit = v.get("currency", "") if k == "amount" else "天" if k in ("presentation", "tenor_days") else ""
        out.append({"key": k, "label": lb, "mark": f.m(f"lc.{k}", lb) if x not in (None, "") else lb, "kind": kind,
                    "value": x, "src": st["src"].get(k, "empty"), "options": opts or [], "unit": unit, "scale": 1,
                    **({"labels": {c: f"{c} {n}" for c, n in service.CURRENCY_LABEL.items()}} if k == "currency" else {}),
                    **({"custom": True} if k == "tolerance" else {})})
    return {"fields": out, "consent": None, "locked": not drafting(), "lines": []}


def _lc_check(c, f):
    v = service.m()["f"]
    mode = c["props"]["mode"]
    items, rows, docs_, lines = [], [], [], []
    if mode == "import" and v.get("goods"):
        g = service.goods_result()
        if g and not g["license"]:
            items.append({"light": "green", "title": "免證輸入", "text": f"貨品分類號列 {g['hs']}（示範對照：{g['name']}）。", "rule": "輸入規定"})
        elif g:
            items.append({"light": "yellow", "title": "需輸入許可證", "text": f"貨品分類號列 {g['hs']}（示範對照：{g['name']}）。待辦：申請輸入許可證。", "rule": "輸入規定"})
        else:
            items.append({"light": "yellow", "title": "貨品分類號列", "text": "示範對照表查無此貨品，請確認貨品分類號列。", "rule": "輸入規定"})
    if mode == "rules":
        for ch in service.checks():
            light = "green" if ch["ok"] else "yellow"
            k = ch["key"]
            if k == "ship_expiry":
                text = f"最後裝運日 {f.m('lc.latest_ship')}；有效期限 {f.m('lc.expiry')}。"
            elif k == "presentation":
                text = f"有效期限距最後裝運日 {ch['gap']} 天，{'不短於' if ch['ok'] else '短於'}提示期間 {f.m('lc.presentation')}。"
            elif k == "insurance":
                text = (f"貿易條件 {v['incoterm']}，應提示保險單據（投保金額 110%）" + ("。" if ch["ok"] else "，目前未列。")) if ch["need"] else \
                    (f"貿易條件 {v['incoterm']}，由買方自行投保" + ("。" if ch["ok"] else "，不應要求受益人提供保險單。"))
            elif k == "tolerance":
                text = f"容許金額 {money(v['currency'], ch['lo'])}～{money(v['currency'], ch['hi'])}。" if ch["lo"] != ch["hi"] else f"無容差，金額 {f.m('lc.amount')}。"
            elif k == "partial":
                text = f"分批裝運：{ch['partial']}；轉運：{ch['transship']}。"
            else:
                text = "SWIFT 代碼格式正確。" if ch["ok"] else "SWIFT 代碼須為 8 或 11 碼英數字。"
            items.append({"light": light, "title": ch["title"], "text": text, "rule": ch["rule"]})
    if mode == "docs":
        on = set(service.docs())
        tpl = engine.policy()["doc_templates"]
        for k, d in tpl.items():
            if (k == "awb" and v.get("transport") != "空運" and k not in on) or (k == "bl" and v.get("transport") == "空運" and k not in on):
                continue
            docs_.append({"key": k, "label": d["label"], "copies": d["copies"], "on": k in on})
        items = [it for it in _lc_check({"props": {"mode": "rules"}}, f)["items"] if it["title"] == "保險單據"]
    if mode == "calc" and v.get("amount"):
        rows = [["本次動用", f"{f.m('lc.amount')}（約 {f.m('lc.twd')}）"], ["保證金", f"{f.m('lc.margin')}（約 {f.m('lc.margin_twd')}）"], ["預估手續費", f.m("lc.fee")]]
        if v.get("has_limit") == "尚未核有":
            lines.append("待辦：申請開狀額度（屬授信，由本行授信人員審核）。")
    return {"mode": mode, "items": items, "rows": rows, "docs": docs_, "lines": lines, "locked": not drafting()}


def _doc_preview(c, f):
    return {"code": "LC-APP", "form": forms.application(f), "needed": False, "done": False, "editable": False}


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
    elif name == "lc_doc":
        service.toggle_doc(str(value.get("key")))
    elif name == "lc_submit":
        service.submit(confirm)
    elif name == "open":
        target = str(value.get("panel"))
        if target not in SPECS:
            raise state.ActionError("查無此頁")
        steps_.goto(_M, target)
        return {"panel": target, "component": "", "field": ""}
    else:
        raise state.ActionError("查無此動作")
    return None
