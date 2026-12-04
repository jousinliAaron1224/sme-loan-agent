"""客戶端 API（組員 sme-loan-agent 的 backend/app/main.py 改成 router）：/api/x → /api/partner/x。

客戶端不需要行員登入（主程式要把 /api/partner/ 列為公開例外）。沒有 SPA fallback；憑證圖片改走 /api/partner/source-images/{檔名}。
錯誤處理照原本：ActionError → 400 {error}、KeyError → 404 {error: 查無資料}、NeedConfirm → 409 {confirm}。
"""
from __future__ import annotations

import re
from typing import Callable

from fastapi import APIRouter, Body, Header, HTTPException, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from fastapi.routing import APIRoute

from . import bank, progress, state
from .agent import loop
from .config import SOURCES_DIR
from .engine import store
from .engine.products import conditions
from .engine.text import clean
from .evidence import used
from .llm.gateway import get_gateway
from .modules import handlers, registry
from .modules.sme_loan import facts as fx
from .modules.sme_loan import flow, forms, present, service
from .modules.sme_loan.const import CID
from .state import ActionError, NeedConfirm


class PartnerRoute(APIRoute):
    """APIRouter 不能掛 exception_handler，改在路由層把客戶端的例外轉成原本的回應。"""

    def get_route_handler(self) -> Callable:
        handler = super().get_route_handler()

        async def wrapped(request: Request) -> Response:
            try:
                return await handler(request)
            except ActionError as exc:
                return JSONResponse({"error": str(exc)}, status_code=400)
            except NeedConfirm as exc:
                return JSONResponse({"confirm": clean(exc.payload)}, status_code=409)
            except KeyError:
                return JSONResponse({"error": "查無資料"}, status_code=404)

        return wrapped


router = APIRouter(prefix="/api/partner", route_class=PartnerRoute, tags=["partner"])


def reset() -> None:
    """主程式 /api/reset 呼叫：客戶端回 demo 初始狀態。"""
    state.reset()


@router.get("/health")
def health():
    gw = get_gateway()
    return {"ok": True, "provider": gw.provider.name, "model": gw.provider.model, "error": gw.last_error}


@router.post("/demo/reset")
def demo_reset():
    reset()
    return {"ok": True}


@router.get("/modules")
def modules():
    return [{"id": m["id"], "name": m["name"]} for m in registry.active()]


# ---------- 客戶 ----------
def view(focus: dict | None = None, callback: bool = False) -> dict:
    h = handlers.get()
    h.tick()
    s = state.get()
    f = h.facts()
    panels, steps = h.panels(f), h.steps(f)
    nodes = progress.view(s["progress"], state.clock) if s["progress"] else []
    h.decorate(nodes)
    out = {"epoch": s["epoch"], "company": h.company(), "started": bool(s["module"]), "stage": s["stage"],
           "module": next((m["name"] for m in registry.active() if m["id"] == s["module"]), ""), "chat": s["chat"], "panels": panels, "steps": steps, "at": s["at"], "progress": nodes,
           "parked": [{"index": i, "label": "已送出的申請" if p["stage"] == "submitted" else "填寫中的申請"} for i, p in enumerate(s["parked"])],
           "callback": s["callback"]["slot"] if s["callback"] else None, "slots": h.SLOTS, "situation": h.situation(), "focus": focus, "open_callback": callback}
    out["module_id"] = s["module"] or ""  # 企業服務首頁（#/business）判斷目前在哪個模組
    out["facts"] = f.public(used(panels) | used(steps) | used(nodes))
    return clean(out)


@router.get("/customer")
def customer():
    with state.LOCK:
        return view()


@router.post("/customer/chat")
def chat(body: dict = Body(default={})):
    text = str(body.get("text") or "").strip()[:500]
    if not text:
        raise ActionError("請輸入內容")
    with state.LOCK:
        s = state.get()
        epoch, before = s["epoch"], list(s["chat"])
        state.say(text, who="owner")
        if not s["module"]:
            if re.search(r"真人|回電|找行員|專員", text):
                state.say("請選擇方便的時段，由行員回電說明。")
                state.save()
                return {"state": view(callback=True), "confirm": None}
            mod, other = registry.dispatch(text)
            if mod is None:
                state.say(f"{registry.offer()}。其他業務請預約行員回電。" if other else f"{registry.offer()}。{handlers.get().first_question()}")
                state.save()
                return {"state": view(callback=False), "confirm": None}
            handlers.get(mod).begin()
            state.save()
    res = loop.reply(text, before)
    with state.LOCK:
        if state.get()["epoch"] == epoch:  # 回覆期間被重置就丟掉
            if res["text"]:
                state.say(res["text"], facts=clean(res["facts"]), options=res["options"])
            state.save()
        return {"state": view(res["focus"], res["callback"]), "confirm": clean(res["confirm"])}


@router.post("/customer/start")
def start(body: dict = Body(default={})):
    """從企業服務首頁點「開始辦理」直接進入模組（不經首頁開場畫面）；開場問句沿用對話紀錄。"""
    mod = str(body.get("module") or "")
    if mod not in {m["id"] for m in registry.active()}:
        raise ActionError("查無此服務")
    with state.LOCK:
        if not state.get()["module"]:
            handlers.get(mod).begin()
            state.save()
        return {"state": view()}


@router.post("/customer/event")
def event(body: dict = Body(default={})):
    value = body.get("value") if isinstance(body.get("value"), dict) else {}
    with state.LOCK:
        focus = handlers.get().event(str(body.get("event")), value, bool(body.get("confirm")))
        state.save()
        return {"state": view(focus)}


@router.post("/customer/callback")
def callback(body: dict = Body(default={})):
    with state.LOCK:
        handlers.get().book_callback(str(body.get("slot")))
        state.save()
        return {"state": view()}


@router.get("/customer/estimate")
def estimate(code: str, amount: int, months: int):
    with state.LOCK:
        card, f = service.estimate_data(code, amount, months)
        return {"card": card, "facts": f.public(used(card))}


@router.get("/customer/forms/{code}")
def form(code: str):
    with state.LOCK:
        h = handlers.get()
        if code in getattr(h, "FORMS", {}):  # 其他模組的表單（例：企業開戶申請書 BA-APP）
            out, f = h.form(code)
            return {"form": out, "facts": clean(f.public(used(out)))}
        if code not in forms.FORMS or not state.get()["product_code"]:
            raise ActionError("查無此表單")
        f = fx.build()
        out = forms.FORMS[code](f)
        return {"form": out, "facts": clean(f.public(used(out)))}


@router.get("/payroll/media")
def payroll_media():
    """薪資轉帳的示範媒體檔下載（完整內容只在這裡提供；畫面與其他 API 一律遮罩）。"""
    with state.LOCK:
        if state.get()["module"] != "payroll":
            raise ActionError("查無此檔案")
        try:
            body = handlers.get().media_file()
        except ValueError as exc:
            raise ActionError(str(exc)) from exc
    return Response(body, media_type="text/plain; charset=cp950", headers={"Content-Disposition": 'attachment; filename="payroll-demo.txt"'})


@router.get("/products/{code}")
def product(code: str):
    p = store.product(code)
    if p is None:
        raise ActionError("查無此方案")
    docs = store.documents_plain()
    codes = [d["code"] for d in store.policy()["documents"] if d["when"] == "always"] + p["documents_extra"]
    with state.LOCK:
        f = fx.build()
    g, c = p["sme_guarantee"], code
    out = {"code": c, "name": p["name"], "target": p["target"], "plain_summary": present.summary(f, p),
           "amount": f.m(f"prd.{c}.amount"), "tenor": f.m(f"prd.{c}.tenor"), "rate": f"{f.m(f'prd.{c}.rate_lo')}～{f.m(f'prd.{c}.rate_hi')}", "rate_range": p["rate_range"],
           "guarantee": f"保證 {f.m(f'prd.{c}.ratio')}，手續費年率 {f.m(f'prd.{c}.fee')}" if g["required"] else f"可搭配，保證 {f.m(f'prd.{c}.ratio')}" if g["ratio"] else "不適用",
           "conditions": conditions(p), "documents": [{"code": x, "plain_name": docs[x]["plain_name"]} for x in sorted(set(codes))], "source": p["source"]}
    return {"product": out, "facts": f.public(used(out))}


@router.get("/documents/{code}")
def document(code: str):
    if code.startswith("BA"):  # 企業開戶的文件代碼
        with state.LOCK:
            return clean(handlers.HANDLERS["biz-account"].document(code))
    d = store.documents_plain()[code]
    when = next(x["when"] for x in store.policy()["documents"] if x["code"] == code)
    cond = {"always": "每件申請必備", "secured": "有擔保品", "audited_threshold": "總授信達 3,000 萬元", "sme_guarantee": "申請信保", "guarantor": "有保證人"}
    out = {"code": code, "name": d["name"], "plain_name": d["plain_name"], "desc": d["desc"], "where": d["where"], "when": cond[when], "item": None, "has_form": False, "source": []}
    with state.LOCK:
        if state.get()["product_code"]:
            out["item"] = next((i for i in service.checklist()["items"] if i["code"] == code), None)
            out["has_form"] = code in forms.FORMS
            out["source"] = flow.source_of(code, state.get()["docs"].get(code))
    return clean(out)


@router.get("/sources")
def sources():
    """憑證頁與欄位位置（不含欄位值），前端載一次。圖片在 /api/partner/source-images/{image}。"""
    from .evidence import manifest
    def ver(name: str) -> str:  # 圖片重新產生後網址跟著變，瀏覽器不會沿用舊圖（框的位置與圖對不上）
        f = SOURCES_DIR / name
        return f"{name}?v={int(f.stat().st_mtime)}" if f.is_file() else name
    return {k: {"title": d["title"], "code": d["doc_code"], "image": ver(d["pages"][0]["image"]), "ratio": round(d["pages"][0]["height"] / d["pages"][0]["width"], 4),
                "fields": {x["field"]: {"label": x["label"], "bbox": x["bbox"]} for x in d["pages"][0]["fields"]}} for k, d in manifest().items()}


@router.get("/source-images/{name}")
def source_image(name: str):
    """憑證圖片（原本掛在 /sources/ 的靜態檔）。只給 data/partner/demo/sources/ 裡的 png。"""
    path = (SOURCES_DIR / name).resolve()
    if not re.fullmatch(r"[\w-][\w.-]*\.png", name) or path.parent != SOURCES_DIR.resolve() or not path.is_file():
        raise HTTPException(404, "查無此檔案")
    return FileResponse(path, media_type="image/png", headers={"Cache-Control": "no-cache"})


# ---------- 銀行端介面（之後和朋友的專案整合） ----------
def _bank_auth(token: str) -> None:
    if bank.mode() != "external" or not bank.token() or token != bank.token():
        raise ActionError("銀行端介面沒有開啟")


@router.get("/bank/case")
def bank_case(x_bank_token: str = Header(default="")):
    _bank_auth(x_bank_token)
    with state.submitted_case():
        return clean(service.package())


@router.post("/bank/events")
def bank_event(body: dict = Body(default={}), x_bank_token: str = Header(default="")):
    """{stage, status: "done"}：推進銀行端節點。"""
    _bank_auth(x_bank_token)
    with state.submitted_case():
        n = next((x for x in state.get()["progress"] if x["stage"] == body.get("stage") and x["kind"] == "bank"), None)
        if n is None or body.get("status") != "done":
            raise ActionError("沒有這個節點")
        n["bank_status"] = "done"
        service.tick()
    state.save()
    return {"ok": True}
