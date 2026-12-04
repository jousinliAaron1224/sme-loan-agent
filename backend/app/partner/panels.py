"""F-42 工作頁（共用）。spec：{panel_id, title, components:[{type, id, props, bind}]}，元件只能來自白名單。
畫面要的資料由模組的 hydrate 依目前案件算出來，spec 本身不能帶數字或 HTML。"""
from __future__ import annotations

import re

WHITELIST: dict[str, set[str]] = {
    "form": {"fields"}, "slider": set(), "checklist": set(), "calc_card": set(), "product_cards": set(), "health_lights": set(),
    "question_answer": set(), "doc_preview": {"code"},
    "ba_form": {"fields"}, "ubo_table": set(), "booking": set(),  # 企業開戶
    "roster_table": {"mode"}, "payfile": set(),  # 薪資轉帳
    "lc_check": {"mode"},  # 進口開狀
}
BINDS = {"slider": {"case.requested_amount", "case.tenor_months"}}


class SpecError(ValueError):
    pass


def validate(spec, fields: set[str], doc_codes: set[str]) -> dict:
    """不合法就丟 SpecError，呼叫端改用預設面板。"""
    if not isinstance(spec, dict) or set(spec) - {"panel_id", "title", "components"}:
        raise SpecError("spec")
    title = spec.get("title")
    if not isinstance(title, str) or not 1 <= len(title) <= 20 or re.search(r"[<>\d]", title):
        raise SpecError("title")
    comps = spec.get("components")
    if not isinstance(comps, list) or not 1 <= len(comps) <= 4:
        raise SpecError("components")
    out, ids = [], set()
    for i, c in enumerate(comps):
        if not isinstance(c, dict) or set(c) - {"type", "id", "props", "bind"} or c.get("type") not in WHITELIST:
            raise SpecError("component")
        t, props = c["type"], c.get("props") or {}
        if not isinstance(props, dict) or set(props) - WHITELIST[t]:
            raise SpecError("props")
        cid = str(c.get("id") or f"{t}{i}")
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,30}", cid) or cid in ids:
            raise SpecError("id")
        ids.add(cid)
        bind = c.get("bind")
        if t == "slider" and bind not in BINDS["slider"]:
            raise SpecError("bind")
        if t == "form" and (not isinstance(props.get("fields"), list) or not props["fields"] or set(map(str, props["fields"])) - fields):
            raise SpecError("fields")
        if t == "doc_preview" and props.get("code") not in doc_codes:
            raise SpecError("code")
        out.append({"type": t, "id": cid, "props": props, "bind": bind if t == "slider" else None})
    pid = str(spec.get("panel_id") or "panel")
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,30}", pid):
        raise SpecError("panel_id")
    return {"panel_id": pid, "title": title, "components": out}


def push(stack: list[dict], spec: dict, now: str) -> None:
    """新的放最上面並展開；同 id 的移到最上面。"""
    stack[:] = [p for p in stack if p["panel_id"] != spec["panel_id"]]
    for p in stack:
        p["open"] = False
    stack.insert(0, {"panel_id": spec["panel_id"], "spec": spec, "open": True, "created_at": now})
