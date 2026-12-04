from __future__ import annotations

from typing import Any

from fastapi import Body, FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import narrate, report, service, state
from .agent import loop
from .config import STATIC_DIR
from .engine import health as eng_health
from .engine import store
from .engine.products import conditions
from .engine.text import clean, pct, wan
from .kb import search as kb
from .llm.gateway import get_gateway
from .service import NeedConfirm
from .state import STAGES, ActionError

app = FastAPI(title="sme-loan-agent", docs_url=None, redoc_url=None, openapi_url=None)
LIGHTS = {"green": 0, "yellow": 1, "red": 2}


@app.exception_handler(ActionError)
def _err(_: Request, exc: ActionError):
    return JSONResponse({"error": str(exc)}, status_code=400)


@app.exception_handler(KeyError)
def _missing(_: Request, exc: KeyError):
    return JSONResponse({"error": "查不到"}, status_code=404)


@app.exception_handler(NeedConfirm)
def _confirm(_: Request, exc: NeedConfirm):
    return JSONResponse({"confirm": clean(exc.payload)}, status_code=409)


def act(fn, *args, **kw):
    """寫入動作：拿鎖、執行、存檔。失敗（含等待確認）時不留下半套狀態。"""
    with state.LOCK:
        out = fn(*args, **kw)
        state.save()
        return out


@app.get("/api/health")
def health():
    gw = get_gateway()
    return {"ok": True, "provider": gw.provider.name, "model": gw.provider.model, "error": gw.last_error}


@app.post("/api/demo/reset")
def reset():
    state.reset()
    return {"ok": True}


# ---------- 共用 ----------
def product_view(p: dict) -> dict:
    docs = store.documents_plain()
    codes = [d["code"] for d in store.policy()["documents"] if d["when"] == "always"] + p["documents_extra"]
    g = p["sme_guarantee"]
    return {"code": p["code"], "name": p["name"], "target": p["target"], "plain_summary": p["plain_summary"], "amount_max": p["amount_max"],
            "tenor_months_max": p["tenor_months_max"], "rate_range": p["rate_range"], "guarantee": g, "conditions": conditions(p),
            "documents": [{"code": c, "name": docs[c]["name"], "plain_name": docs[c]["plain_name"]} for c in sorted(set(codes))],
            "source": p["source"]}


@app.get("/api/products")
def products():
    return [product_view(p) for p in store.products()]


@app.get("/api/products/{code}")
def product(code: str):
    p = store.product(code)
    if p is None:
        raise ActionError("查不到這個方案")
    return product_view(p)


@app.get("/api/documents/{code}")
def document(code: str, case_id: str | None = None):
    d = store.documents_plain()[code]
    when = next(x["when"] for x in store.policy()["documents"] if x["code"] == code)
    cond = {"always": "每件申請都要", "secured": "有擔保品時", "audited_threshold": "總借款達 3,000 萬", "sme_guarantee": "申請信保時", "guarantor": "有保證人時"}
    out = {"code": code, "name": d["name"], "plain_name": d["plain_name"], "where": d["where"], "when": cond[when], "item": None, "has_form": code in report.FORMS}
    if case_id and state.case(case_id)["product_code"]:
        out["item"] = next((i for i in service.checklist(case_id)["items"] if i["code"] == code), None)
    return clean(out)


@app.get("/api/cases/{case_id}/forms/{code}")
def forms(case_id: str, code: str):
    state.case(case_id)
    if code not in report.FORMS:
        raise ActionError("沒有這份表單")
    return report.FORMS[code](case_id)


# ---------- 企業主 ----------
def customer_view(case_id: str) -> dict:
    s, eff, b = service._case(case_id)
    q = service.next_question(case_id) if s["stage"] == "consult" else None
    p = store.product(s["product_code"])
    stage = s["stage"]
    bar = ["consult", "prepare", "rm_review", "in_review"] + (["guarantee"] if p and p["sme_guarantee"]["required"] else []) + ["signing", "disbursed"]
    cur = bar.index("prepare" if stage == "supplement" else stage)
    out: dict[str, Any] = {
        "case_id": case_id, "company": b["name"], "stage": stage,
        "stage_label": "待補件" if stage == "supplement" else STAGES[stage], "bar": [{"key": k, "label": "待補件" if k == "prepare" and stage == "supplement" else STAGES[k],
                                               "state": "done" if i < cur else "now" if i == cur else "next"} for i, k in enumerate(bar)],
        "chat": s["chat"], "handoff": s["handoff"], "rm_name": state.get()["rm_name"],
        "question": {"key": q, "text": service.QUESTION_TEXT[q], "options": service.options(case_id, q)} if q else None,
        "answers": [{"key": k, "label": service.answer_label(case_id, k, v)} for k, v in s["answers"].items()],
        "recommend": service.recommend(case_id), "product": product_view(p) if p else None,
        "terms": service.estimate(p["code"], eff["requested_amount"], eff["tenor_months"]) if p and _fits(p, eff) else None,
        "amount": eff["requested_amount"], "months": eff["tenor_months"],
        "editable": stage in state.EDITABLE, "checklist": service.checklist(case_id) if p else None,
        "consent": s["consent"], "todos": [{k: t[k] for k in ("id", "code", "kind", "title", "where", "choices", "done", "reply", "file")} for t in s["todos"]]
        if s["stage"] == "supplement" else [],
        "check": None, "notice": bool(s["returns"]),
    }
    if s["consent"] and p:
        r = service.health(case_id)
        cv = r["crossval"]
        iss = [{k: i[k] for k in ("key", "light", "title", "advice", "why", "sources")} for i in r["issues"] if not i["rm_only"]]
        out["check"] = {
            "year": cv["year"],
            "flows": [{"label": "財報營收", "value": cv["flows"]["revenue"], "doc": "D04"}, {"label": "401 銷售額", "value": cv["flows"]["vat"], "doc": "D05"},
                      {"label": "存摺進帳", "value": cv["flows"]["inflow"], "doc": None}],
            "flow_light": max((c["light"] for c in cv["checks"] if c["id"] in ("X-01", "X-02", "X-03")), key=LIGHTS.get, default="green"),
            "lights": [{"key": k, "label": v["plain"], "light": v["light"], "reasons": [f"{i['label']}：{i['reason']}" for i in v["items"]],
                        "sources": sorted({x for i in v["items"] for x in i["source"].split("、")})} for k, v in r["fivep"]["parts"].items()],
            "issues": iss}
    return clean(out)


def _fits(p: dict, eff: dict) -> bool:
    return eff["requested_amount"] <= p["amount_max"] and eff["tenor_months"] <= p["tenor_months_max"]


@app.get("/api/customer")
def customer_default():
    with state.LOCK:
        return customer_view(state.get()["protagonist"])


@app.get("/api/customer/{case_id}")
def customer(case_id: str):
    with state.LOCK:
        return customer_view(case_id)


@app.post("/api/customer/{case_id}/{action}")
def customer_action(case_id: str, action: str, body: dict = Body(default={})):
    state.case(case_id)
    ok = bool(body.get("confirm"))
    text = str(body.get("text") or "")
    if action == "chat":
        if not text.strip():
            raise ActionError("請輸入訊息")
        with state.LOCK:
            chat = list(state.case(case_id)["chat"])
            state.say(case_id, text.strip()[:500], who="owner")
        res = loop.reply("customer", case_id, text.strip()[:500], chat)
        with state.LOCK:
            if res["text"]:
                state.say(case_id, res["text"])
            state.save()
            return {"state": customer_view(case_id), "view": res["view"], "confirm": clean(res["confirm"])}
    if action in ("message", "todo") and text.strip():
        q = next((t["title"] for t in state.case(case_id)["todos"] if t["id"] == body.get("id")), "") if action == "todo" else ""
        narrate.warm(q, text.strip()[:500])
    fns = {
        "answer": lambda: service.answer(case_id, str(body.get("key")), body.get("value")),
        "restart": lambda: service.restart(case_id),
        "select": lambda: service.select_product(case_id, str(body.get("code"))),
        "terms": lambda: service.set_terms(case_id, body.get("amount"), body.get("months")),
        "load": lambda: service.load_documents(case_id, body.get("code")),
        "check": lambda: service.give_consent(case_id),
        "submit": lambda: service.submit(case_id, ok),
        "todo": lambda: service.complete_todo(case_id, int(body.get("id") or 0), text),
        "handoff": lambda: service.handoff(case_id, ok),
        "message": lambda: service.owner_message(case_id, text),
    }
    if action not in fns:
        raise ActionError("沒有這個動作")
    act(fns[action])
    with state.LOCK:
        return {"state": customer_view(case_id)}


@app.get("/api/customer/{case_id}/estimate")
def estimate(case_id: str, code: str, amount: int, months: int):
    return service.estimate(code, amount, months)


@app.get("/api/cases/{case_id}/notice")
def notice(case_id: str):
    f = report.supplement_notice(case_id)
    if f is None:
        raise ActionError("沒有補件通知書")
    return f


# ---------- 行員 ----------
DIR_STAGES = ["rm_review", "supplement", "prepare", "in_review"]


@app.get("/api/rm/cases")
def rm_cases():
    with state.LOCK:
        out = []
        for cid, s in state.get()["cases"].items():
            if s["stage"] not in DIR_STAGES:
                continue
            _, eff, b = service._case(cid)
            lights = service.health(cid)["fivep"]["lights"] if s["consent"] else None
            out.append({"case_id": cid, "company": b["name"], "stage": s["stage"], "stage_label": STAGES[s["stage"]], "industry": b["industry_label"],
                        "amount": eff["requested_amount"], "product_code": s["product_code"], "lights": lights, "handoff": s["handoff"]})
        # 還在諮詢但找了真人的案件也要讓行員看到
        for cid, s in state.get()["cases"].items():
            if s["stage"] == "consult" and s["handoff"]:
                _, eff, b = service._case(cid)
                out.append({"case_id": cid, "company": b["name"], "stage": "consult", "stage_label": "諮詢", "industry": b["industry_label"],
                            "amount": eff["requested_amount"], "product_code": None, "lights": None, "handoff": True})
        return clean({"stages": [{"key": k, "label": STAGES[k]} for k in DIR_STAGES + ["consult"]], "cases": out, "rm_name": state.get()["rm_name"]})


def rm_view(case_id: str) -> dict:
    s, eff, b = service._case(case_id)
    r = service.health(case_id)
    p = store.product(s["product_code"])
    cv, nd = r["crossval"], r["need"]
    full = s["stage"] != "consult" and s["consent"]
    out = clean({
        "case_id": case_id, "company": b["name"], "stage": s["stage"], "stage_label": STAGES[s["stage"]], "amount": eff["requested_amount"],
        "months": eff["tenor_months"], "product": product_view(p) if p else None, "lights": r["fivep"]["lights"], "ready": full,
        "basics": [["統一編號", b["tax_id"]], ["負責人", f"{b['responsible_person']['name']}　{b['responsible_person']['id_no']}"], ["行業", b["industry_label"]],
                   ["成立", f"{b['founded_year']} 年"], ["資本額", wan(b["capital"])], ["員工", f"{b['employees']} 人"],
                   ["用途", eff["purpose_text"]], ["期間", f"{eff['tenor_months']} 個月"], ["信保", "申請" if eff.get("sme_guarantee_requested") else "無"],
                   ["保證人", "、".join(g["name"] for g in eff["guarantors"]) or "無"]],
        "checklist": service.checklist(case_id) if p else None,
        "crossval": [{"title": c["title"], "a": f"{c['a']['label']} {eng_health.num(c['a']['value'], c['unit'])}",
                      "b": f"{c['b']['label']} {eng_health.num(c['b']['value'], c['unit'])}", "diff": eng_health.diff_text(c), "light": c["light"],
                      "causes": c["causes"], "sources": c["sources"]} for c in cv["checks"]],
        "fivep": [{"key": k, "label": v["label"], "light": v["light"], "score": v["score"], "items": v["items"]} for k, v in r["fivep"]["parts"].items()],
        "need": [["週轉金需求", wan(nd["wc_need"])], ["短期借款", wan(nd["short_debt"])], ["超額現金", wan(nd["excess_cash"])], ["試算需求", wan(nd["wc_cap"])],
                 ["申請／試算", pct(nd["request_to_cap"], 0)]] if nd["is_wc"] else [["總借款占營收", pct(nd["loan_to_revenue"])], ["DSCR", f"{nd['dscr']:.2f} 倍"]],
        "questions": [{"text": i["rm_question"], "light": i["light"], "why": i["why"], "sources": i["sources"], "answer": report._answer(s, i)} for i in r["issues"]],
        "todos": s["todos"], "thread": s["thread"], "chat": state.get()["rm_chat"].get(case_id, []), "opinion": s["opinion"], "notice": bool(s["returns"]),
        "guarantee": bool(eff.get("sme_guarantee_requested")),
        "audit": [a for a in reversed(state.get()["audit"]) if a["case_id"] == case_id],
        "can_decide": s["stage"] == "rm_review"})
    if not full:  # 企業主還沒同意查詢前，行員看不到聯徵與分析
        out |= {"crossval": [], "fivep": [], "need": [], "questions": [], "lights": {"red": 0, "yellow": 0, "green": 0}}
    return out


def _need_consent(case_id: str) -> None:
    if not state.case(case_id)["consent"]:
        raise ActionError("企業主還沒同意查詢")


@app.get("/api/rm/cases/{case_id}")
def rm_case(case_id: str):
    with state.LOCK:
        return rm_view(case_id)


@app.get("/api/rm/cases/{case_id}/report")
def rm_report(case_id: str):
    with state.LOCK:
        _need_consent(case_id)
        return report.credit_report(case_id)


@app.get("/api/rm/cases/{case_id}/guarantee")
def rm_guarantee(case_id: str):
    with state.LOCK:
        return report.guarantee_form(case_id)


@app.get("/api/rm/cases/{case_id}/return_items")
def rm_return_items(case_id: str):
    with state.LOCK:
        _need_consent(case_id)
        return clean(service.return_items(case_id))


@app.post("/api/rm/cases/{case_id}/{action}")
def rm_action(case_id: str, action: str, body: dict = Body(default={})):
    state.case(case_id)
    ok, text = bool(body.get("confirm")), str(body.get("text") or "")
    if action == "chat":
        if not text.strip():
            raise ActionError("請輸入訊息")
        with state.LOCK:
            log = state.get()["rm_chat"].setdefault(case_id, [])
            before = list(log)
            log.append({"id": state.next_id(), "who": "user", "text": text.strip()[:500], "at": state.now()})
        res = loop.reply("rm", case_id, text.strip()[:500], before)
        with state.LOCK:
            if res["text"]:
                state.get()["rm_chat"].setdefault(case_id, []).append(
                    {"id": state.next_id(), "who": "agent", "text": res["text"], "at": state.now(), "sources": res["sources"]})
            state.save()
            return {"state": rm_view(case_id), "view": res["view"], "confirm": clean(res["confirm"])}
    fns = {
        "return": lambda: service.return_case(case_id, list(body.get("codes") or []), str(body.get("note") or ""), ok),
        "review": lambda: service.send_to_review(case_id, ok),
        "message": lambda: service.rm_message(case_id, text),
        "opinion": lambda: service.save_opinion(case_id, text),
    }
    if action not in fns:
        raise ActionError("沒有這個動作")
    act(fns[action])
    with state.LOCK:
        return {"state": rm_view(case_id)}


@app.get("/api/kb/{doc_id}")
def kb_doc(doc_id: str):
    return clean(kb.docs()[doc_id])


if (STATIC_DIR / "index.html").exists():
    app.mount("/assets", StaticFiles(directory=STATIC_DIR / "assets"), name="assets")

    @app.get("/{path:path}")
    def spa(path: str):
        return FileResponse(STATIC_DIR / "index.html")
