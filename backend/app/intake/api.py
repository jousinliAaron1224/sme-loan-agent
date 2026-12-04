"""後台收件 API（要行員登入；/api/intake/* 不在公開白名單）。

權限（工程預設）：企業貸款、進口開狀 → rm、credit_reviewer、admin；企業開戶、薪資轉帳 → rm、admin。
"""
from __future__ import annotations

import copy

from fastapi import APIRouter, Body, HTTPException, Request
from fastapi.responses import FileResponse

from ..auth.deps import current_user, forbidden_roles, request_actor
from . import media, seed, store

# 啟動時收件是空的就載入示範收件 8 件（F-339；同一個行程只做一次，已有案件不動）
router = APIRouter(prefix="/api/intake", on_startup=[seed.startup])

MODULE_ROLES = {"sme-loan": ("rm", "credit_reviewer", "admin"), "trade-lc": ("rm", "credit_reviewer", "admin"),
                "biz-account": ("rm", "admin"), "payroll": ("rm", "admin")}
MODES = ("auto", "intake")


def _modules_for(request: Request) -> list[str]:
    role = current_user(request).get("role", "")
    mods = [m for m, roles in MODULE_ROLES.items() if role in roles]
    if not mods:
        raise forbidden_roles(("rm", "credit_reviewer", "admin"))
    return mods


def _case(request: Request, case_id: str) -> dict:
    c = store.get(case_id)
    if c is None:
        raise HTTPException(404, f"查無案件 {case_id}")
    if c["module"] not in _modules_for(request):
        raise forbidden_roles(MODULE_ROLES.get(c["module"], ("admin",)))
    return c


def _row(c: dict) -> dict:
    cur = next((n for n in c["nodes"] if n["id"] == c["current"]), None)
    return {"case_id": c["case_id"], "module": c["module"], "module_name": c["module_name"], "customer": c["customer"],
            "submitted_at": c["submitted_at"], "current": c["current"], "current_label": cur["label"] if cur else "已完成",
            "referral": c.get("referral"), "file_count": len(c.get("files") or [])}


def reset() -> None:
    if any(c.get("referral") for c in store.CASES.values()):
        from ..credit.store import get_credit_store
        get_credit_store().reload()
    store.reset()
    seed.load()  # 重置 Demo：收件回到示範 8 件的初始狀態（F-341）


@router.get("/cases")
def cases(request: Request) -> list[dict]:
    mods = _modules_for(request)
    return [_row(c) for c in store.all_cases() if c["module"] in mods]


@router.get("/cases/{case_id}")
def case_detail(case_id: str, request: Request) -> dict:
    from ..partner import bank
    c = copy.deepcopy(_case(request, case_id))
    out = {**c, "mode": bank.mode(), "audit": store.audit_of(case_id)}
    if c["module"] == "payroll":
        lines = c["internal"].get("媒體檔") or []
        out["media"] = media.parse(lines) if lines else None
    if c["module"] == "trade-lc":
        out["credit_note"] = "開狀額度屬授信，需經授信審查。"
    return out


@router.get("/cases/{case_id}/files/{name}")
def case_file(case_id: str, name: str, request: Request) -> FileResponse:
    """案件文件（F-340）：預覽或開新分頁。只給案件 files 清單裡的檔名。"""
    c = _case(request, case_id)
    p = seed.file_path(c, name)
    if p is None:
        raise HTTPException(404, "查無文件")
    media_type = "application/pdf" if p.suffix == ".pdf" else "image/png" if p.suffix == ".png" else "application/octet-stream"
    return FileResponse(p, media_type=media_type, content_disposition_type="inline", filename=p.name)


@router.post("/cases/{case_id}/advance")
def advance(case_id: str, request: Request) -> dict:
    _case(request, case_id)
    actor, _ = request_actor(request, "行員")
    try:
        node = store.advance(case_id, actor)
    except ValueError as exc:
        raise HTTPException(409, str(exc))
    return {"ok": True, "advanced": node["label"], "case": case_detail(case_id, request)}


@router.post("/cases/{case_id}/refer-credit")
def refer_credit(case_id: str, request: Request) -> dict:
    """交接 #5：進口開狀轉授信審查 → 流程 A 的案件清單（記憶體，重啟消失）多一筆。"""
    c = _case(request, case_id)
    if c["module"] != "trade-lc":
        raise HTTPException(400, "只有進口開狀案件可轉授信審查")
    if c.get("referral"):
        return {"ok": True, "credit_case_id": c["referral"]}
    from ..credit.store import get_credit_store
    cs = get_credit_store()
    user = current_user(request)
    p = c["payload"]
    with cs.lock:
        cid = next((b["customer_id"] for b in cs._borrowers.values() if b.get("name") == c["customer"]), None)
        if cid is None:
            cid = f"LC-{case_id}"
            cs._borrowers[cid] = {"customer_id": cid, "name": c["customer"] or "進口開狀申請人", "bank_interested_party": False}
        credit_id = f"CR-{case_id}"
        cs._cases.append({"case_id": credit_id, "customer_id": cid, "rm_id": user.get("user_id"), "rm_name": user.get("name"),
                          "requested_amount": int(p.get("額度與保證金", {}).get("開狀金額（新臺幣）") or 0), "facility_type": "import_lc",
                          "purpose_code": "import_lc", "purpose_text": f"進口開狀額度（收件 {case_id}）", "tenor_months": 6,
                          "repayment": "到單付款", "secured": False, "collateral_ids": [], "guarantors": [], "sme_guarantee_requested": False,
                          "documents_received": [], "applied_on": c["submitted_at"][:10], "status": "draft", "intake_case": case_id})
    c["referral"] = credit_id
    actor, _ = request_actor(request, "行員")
    store.write_audit(case_id, actor, "轉授信審查", credit_id)
    return {"ok": True, "credit_case_id": credit_id}


@router.get("/mode")
def get_mode(request: Request) -> dict:
    from ..partner import bank
    _modules_for(request)
    return {"mode": bank.mode(), "override": store.mode_override()}


@router.put("/mode")
def put_mode(request: Request, body: dict = Body(default={})) -> dict:
    """demo 切換：auto（逐站自動通過）／intake（後台人工推進）；null＝回到環境變數 BANK_MODE。"""
    _modules_for(request)
    m = body.get("mode")
    if m is not None and m not in MODES:
        raise HTTPException(400, "mode 只能是 auto 或 intake")
    actor, _ = request_actor(request, "行員")
    store.set_mode(m, actor)
    return get_mode(request)


@router.post("/demo/trade-lc")
def demo_trade_lc(request: Request) -> dict:
    """進口開狀客戶端模組還沒做（registry 標 planned）：建一筆示範案件，讓後台流程能展示。"""
    if "trade-lc" not in _modules_for(request):
        raise forbidden_roles(MODULE_ROLES["trade-lc"])
    from .demo import TRADE_LC
    payload, internal, customer, nodes = TRADE_LC()
    case_id = store.submit("trade-lc", payload, internal, nodes, customer, actor="示範")
    return {"ok": True, "case_id": case_id}
