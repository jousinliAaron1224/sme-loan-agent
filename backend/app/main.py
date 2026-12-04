from __future__ import annotations

import re

from fastapi import Body, FastAPI, Header, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import bank, progress, state
from .agent import loop
from .config import DATA_DIR, STATIC_DIR
from .engine import store
from .engine.products import conditions
from .engine.text import clean
from .evidence import used
from .llm.gateway import get_gateway
from .modules import registry
from .modules.sme_loan import facts as fx
from .modules.sme_loan import flow, forms, present, service
from .modules.sme_loan.const import CID
from .state import ActionError, NeedConfirm

app = FastAPI(title="ai-banking-partner", docs_url=None, redoc_url=None, openapi_url=None)


@app.exception_handler(ActionError)
def _err(_: Request, exc: ActionError):
    return JSONResponse({"error": str(exc)}, status_code=400)


@app.exception_handler(KeyError)
def _missing(_: Request, exc: KeyError):
    return JSONResponse({"error": "查不到"}, status_code=404)


@app.exception_handler(NeedConfirm)
def _confirm(_: Request, exc: NeedConfirm):
    return JSONResponse({"confirm": clean(exc.payload)}, status_code=409)


@app.get("/api/health")
def health():
    gw = get_gateway()
    return {"ok": True, "provider": gw.provider.name, "model": gw.provider.model, "error": gw.last_error}


@app.post("/api/demo/reset")
def reset():
    state.reset()
    return {"ok": True}


@app.get("/api/modules")
def modules():
    return [{"id": m["id"], "name": m["name"]} for m in registry.active()]


# ---------- 客戶 ----------
def view(focus: dict | None = None, callback: bool = False) -> dict:
    service.tick()
    s = state.get()
    f = fx.build()
    panels = flow.views(f)
    nodes = progress.view(s["progress"], state.clock) if s["progress"] else []
    for n in nodes:
        if n["stage"] == "brief":
            n["questions"] = service.questions()
    out = {"epoch": s["epoch"], "company": store.borrower(CID)["name"], "started": bool(s["module"]), "stage": s["stage"],
           "module": next((m["name"] for m in registry.active() if m["id"] == s["module"]), ""), "chat": s["chat"], "panels": panels, "progress": nodes,
           "callback": s["callback"]["slot"] if s["callback"] else None, "slots": service.SLOTS, "situation": service.situation(), "focus": focus, "open_callback": callback}
    out["facts"] = f.public(used(panels) | used(nodes))
    return clean(out)


@app.get("/api/customer")
def customer():
    with state.LOCK:
        return view()


@app.post("/api/customer/chat")
def chat(body: dict = Body(default={})):
    text = str(body.get("text") or "").strip()[:500]
    if not text:
        raise ActionError("請輸入訊息")
    with state.LOCK:
        s = state.get()
        epoch, before = s["epoch"], list(s["chat"])
        state.say(text, who="owner")
        if not s["module"]:
            if re.search(r"真人|回電|找行員|專員", text):
                state.say("選一個方便的時段，行員會回電給你。")
                state.save()
                return {"state": view(callback=True), "confirm": None}
            mod, other = registry.dispatch(text)
            if mod is None:
                state.say(f"{registry.offer()}，其他業務可以預約行員回電。" if other else f"{registry.offer()}，想借多少、要用在哪裡？")
                state.save()
                return {"state": view(callback=False), "confirm": None}
            service.begin()
            state.save()
    res = loop.reply(text, before)
    with state.LOCK:
        if state.get()["epoch"] == epoch:  # 回覆期間被重置就丟掉
            if res["text"]:
                state.say(res["text"], facts=clean(res["facts"]))
            state.save()
        return {"state": view(res["focus"], res["callback"]), "confirm": clean(res["confirm"])}


@app.post("/api/customer/event")
def event(body: dict = Body(default={})):
    value = body.get("value") if isinstance(body.get("value"), dict) else {}
    with state.LOCK:
        flow.event(str(body.get("event")), value, bool(body.get("confirm")))
        state.save()
        return {"state": view()}


@app.post("/api/customer/callback")
def callback(body: dict = Body(default={})):
    with state.LOCK:
        service.book_callback(str(body.get("slot")))
        state.save()
        return {"state": view()}


@app.get("/api/customer/estimate")
def estimate(code: str, amount: int, months: int):
    with state.LOCK:
        card, f = service.estimate_data(code, amount, months)
        return {"card": card, "facts": f.public(used(card))}


@app.get("/api/customer/forms/{code}")
def form(code: str):
    with state.LOCK:
        if code not in forms.FORMS or not state.get()["product_code"]:
            raise ActionError("沒有這份表單")
        f = fx.build()
        out = forms.FORMS[code](f)
        return {"form": out, "facts": clean(f.public(used(out)))}


@app.get("/api/products/{code}")
def product(code: str):
    p = store.product(code)
    if p is None:
        raise ActionError("查不到這個方案")
    docs = store.documents_plain()
    codes = [d["code"] for d in store.policy()["documents"] if d["when"] == "always"] + p["documents_extra"]
    with state.LOCK:
        f = fx.build()
    g, c = p["sme_guarantee"], code
    out = {"code": c, "name": p["name"], "target": p["target"], "plain_summary": present.summary(f, p),
           "amount": f.m(f"prd.{c}.amount"), "tenor": f.m(f"prd.{c}.tenor"), "rate": f"{f.m(f'prd.{c}.rate_lo')}～{f.m(f'prd.{c}.rate_hi')}", "rate_range": p["rate_range"],
           "guarantee": f"保證 {f.m(f'prd.{c}.ratio')}，手續費年率 {f.m(f'prd.{c}.fee')}" if g["required"] else f"可搭配，保證 {f.m(f'prd.{c}.ratio')}" if g["ratio"] else "不需要",
           "conditions": conditions(p), "documents": [{"code": x, "plain_name": docs[x]["plain_name"]} for x in sorted(set(codes))], "source": p["source"]}
    return {"product": out, "facts": f.public(used(out))}


@app.get("/api/documents/{code}")
def document(code: str):
    d = store.documents_plain()[code]
    when = next(x["when"] for x in store.policy()["documents"] if x["code"] == code)
    cond = {"always": "每件申請都要", "secured": "有擔保品時", "audited_threshold": "總借款達 3,000 萬", "sme_guarantee": "申請信保時", "guarantor": "有保證人時"}
    out = {"code": code, "name": d["name"], "plain_name": d["plain_name"], "where": d["where"], "when": cond[when], "item": None, "has_form": False, "source": []}
    with state.LOCK:
        if state.get()["product_code"]:
            out["item"] = next((i for i in service.checklist()["items"] if i["code"] == code), None)
            out["has_form"] = code in forms.FORMS
            out["source"] = flow.source_of(code, state.get()["docs"].get(code))
    return clean(out)


@app.get("/api/sources")
def sources():
    """憑證頁與欄位位置（不含欄位值），前端載一次。"""
    from .evidence import manifest
    return {k: {"title": d["title"], "code": d["doc_code"], "image": d["pages"][0]["image"], "ratio": round(d["pages"][0]["height"] / d["pages"][0]["width"], 4),
                "fields": {x["field"]: {"label": x["label"], "bbox": x["bbox"]} for x in d["pages"][0]["fields"]}} for k, d in manifest().items()}


# ---------- 銀行端介面（之後和朋友的專案整合） ----------
def _bank_auth(token: str) -> None:
    if bank.mode() != "external" or not bank.token() or token != bank.token():
        raise ActionError("銀行端介面沒有開啟")


@app.get("/api/bank/case")
def bank_case(x_bank_token: str = Header(default="")):
    _bank_auth(x_bank_token)
    with state.LOCK:
        return clean(service.package())


@app.post("/api/bank/events")
def bank_event(body: dict = Body(default={}), x_bank_token: str = Header(default="")):
    """{stage, status: "done"}：推進銀行端節點。"""
    _bank_auth(x_bank_token)
    with state.LOCK:
        n = next((x for x in state.get()["progress"] if x["stage"] == body.get("stage") and x["kind"] == "bank"), None)
        if n is None or body.get("status") != "done":
            raise ActionError("沒有這個節點")
        n["bank_status"] = "done"
        service.tick()
        state.save()
        return {"ok": True}


app.mount("/sources", StaticFiles(directory=DATA_DIR / "demo" / "sources"), name="sources")
if (STATIC_DIR / "index.html").exists():
    app.mount("/assets", StaticFiles(directory=STATIC_DIR / "assets"), name="assets")

    @app.get("/{path:path}")
    def spa(path: str):
        return FileResponse(STATIC_DIR / "index.html")
