"""以既有 form／product_cards／calc_card／checklist／doc_preview 呈現個人流程。"""
from . import cases, engine, service
from . import session as state


def component(kind: str, key: str, data: dict) -> dict:
    return {"type": kind, "id": key, "props": {}, "bind": None, "data": data}


def fields(keys: list[str]) -> dict:
    p = service.get()
    result = []
    for key in keys:
        value = p["values"].get(key)
        field = {"key": key, "label": engine.LABELS[key], "value": value, "src": p["sources"].get(key, "empty")}
        if key in ("purpose", "applicant", "contact"):
            field.update(kind="text")
        elif key == "months":
            field.update(kind="select", options=[{"label": f"{m} 個月", "value": m} for m in engine.policy()["allowed_months"]], numeric=True)
        else:
            field.update(kind="number", scale=10000, unit="萬元")
        if key == "income_drop":
            field.update(label=f"{field['label']}（選填）", clearable=True)
        result.append(field)
    return {"fields": result, "locked": state.get()["stage"] == "submitted"}


def checklist() -> dict:
    p = service.get()
    doc = p["docs"].get("PL-INCOME")
    valid = bool(doc and doc["income"] == p["values"]["income"])
    item = {"code": "PL-INCOME", "name": "收入證明", "plain_name": "收入證明", "desc": "每月實領收入",
            "where": "可載入收入證明範例", "group": "申請用文件", "prefill": True,
            "status": "received" if valid else "expired" if doc else "missing", "file": doc["file"] if doc else None,
            "todo": "收入已修改，請重新載入文件", "form": bool(doc), "source": [], "load_label": "載入證明範例"}
    return {"items": [item], "received": int(valid), "total": 1, "editable": state.get()["stage"] != "submitted", "groups": ["申請用文件"], "extras": []}


def cards() -> dict:
    result = []
    for loan in service.plans():
        stress = loan["stress"] if loan["stress"]["income_drop"] else None
        pressure = stress or loan["baseline"]
        cashflow = service.cashflow(loan)
        nums = [["試算年利率／期數", f"{loan['annual_rate'] * 100:g}%／{loan['months']} 個月"],
                ["每月還款", f"{loan['monthly_payment']:,.2f} 元"],
                ["總還款金額", engine.wan(loan["total_repayment"])],
                ["總利息", engine.wan(loan["total_interest"])]]
        if cashflow is None:
            nums.append(["還款後每月結餘", engine.wan(loan["baseline"]["remaining"])])
        conditions = [pressure["verdict"]]
        why = ["月底結餘＝實領收入－生活支出－既有貸款月付－本案月付。"]
        if stress:
            nums.append(["收入減少後結餘", engine.wan(stress["remaining"])])
            conditions.insert(0, f"收入減少 {engine.wan(stress['income_drop'])}")
            why.append("收入變動時，貸款月付維持原值。")
        result.append({"code": loan["code"], "link_code": False, "name": f"{engine.wan(loan['amount'])}｜{loan['name']}",
                       "cashflow": cashflow,
                       "summary": loan["reason"], "selected": service.get()["selected"] == loan["code"],
                       "nums": nums,
                       "conditions": conditions,
                       "more": [["生活緩衝", engine.wan(pressure["buffer"])], ["緩衝餘裕（負值為不足）", engine.wan(pressure["buffer_margin"])],
                                ["與原案總利息差額", engine.wan(loan["interest_difference"])], ["末期還款", engine.wan(loan["final_payment"])]],
                       "why": why})
    return {"cards": result, "locked": state.get()["stage"] == "submitted"}


def preview(form: dict, code="PL-DRAFT") -> dict:
    return component("doc_preview", code, {"code": code, "form": form, "needed": False, "done": False, "editable": False})


def summary(step: str) -> str:
    values = service.get()["values"]
    if step == "basic":
        return f"{values['purpose']}・{engine.wan(values['amount'])}"
    if step == "plans":
        loan = service.selected()
        return f"{engine.wan(loan['amount'])}・{loan['months']} 個月"
    if step == "docs":
        return "申請資料與收入證明已備妥"
    return ""


def components(step: str) -> list[dict]:
    if step == "basic":
        return [component("form", "basic", fields(engine.BASIC + ["deferred", "months"]))]
    if step == "plans":
        return [component("form", "scenario", fields(["income_drop"])), component("product_cards", "personal-plans", cards())]
    if step == "docs":
        loan = service.selected()
        stress = loan["stress"]
        remaining = (["收入下滑後月底結餘", engine.wan(stress["remaining"])] if stress["income_drop"]
                     else ["還款後月底結餘", engine.wan(loan["baseline"]["remaining"])])
        return [component("calc_card", "selected-calculation", {"name": "已確認方案", "rows": [
                    ["借款金額", engine.wan(loan["amount"])], ["每月還款", engine.wan(loan["monthly_payment"])],
                    remaining]}),
                component("form", "application", fields(["applicant", "contact"])),
                component("checklist", "docs", checklist()), preview(service.draft_form())]
    return [preview(service.draft_form())]


def view(focus: dict | None = None) -> dict:
    s, p = state.get(), service.get()
    sent = s["stage"] == "submitted"
    steps, panels, progress = [], [], []
    if sent:
        case = cases.read()[p["case_id"]]
        for key, label, status in [("received", "已收件", "done"), ("review", "待銀行審查", "running")]:
            progress.append({"stage": key, "label": label, "status": status, "agent": "", "activity": "", "agents": [], "progress": 1 if status == "done" else 0,
                             "eta": "", "blocker": None, "done_at": case["submitted_at"] if status == "done" else "", "kind": "bank"})
        panels = [{"panel_id": "submitted", "title": f"案件編號 {case['case_id']}", "open": p.get("receipt_open", True),
                   "components": [preview(case["draft"])]}]
    elif s["started"]:
        frontier = service.frontier()
        for i, (key, title) in enumerate(service.STEPS):
            status = service.status(key)
            opened = key == s["at"]
            can_next = engine.complete(p["values"]) if key == "basic" else bool(service.selected()) if key == "plans" else service.docs_ready() if key == "docs" else True
            steps.append({"panel_id": key, "no": i + 1, "title": title, "status": status if status == "stale" else "current" if opened else status if status == "done" else "ready" if key == frontier else "locked",
                          "open": opened, "can_open": i <= service.IDS.index(frontier),
                          "summary": summary(key) if status == "done" and not opened else "",
                          "can_back": i > 0, "can_next": can_next,
                          "components": components(key) if opened else []})
    source = p.get("budget", {}).get("actual")
    return {"epoch": s["epoch"], "company": p["values"].get("applicant", "個人客戶"), "started": s["started"], "module_id": service.MODULE,
            "module": "個人信貸", "stage": s["stage"], "chat": s["chat"], "steps": steps, "panels": panels, "progress": progress, "at": s["at"],
            "parked": [{"index": i, "label": x["personal"]["case_id"] or "填寫中的個人申請"} for i, x in enumerate(s["parked"])],
            "facts": {}, "callback": None, "slots": [], "situation": [], "focus": focus, "open_callback": False,
            "case_id": p["case_id"],
            "budget_source": {k: source[k] for k in ("source", "account", "scope")} if source else None}
