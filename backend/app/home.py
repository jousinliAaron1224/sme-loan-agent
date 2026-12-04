"""首頁資料（F-89，README 14.5）：海報、我的待辦、最新公告。

鐵律 19：這裡**只用程式從資料算**，不呼叫模型、不連網；任何一塊資料讀不到都不讓首頁壞掉（那張海報改成「目前沒有…」）。
日期一律用資料的 as_of（2026-11-30）算「30 天內」「近 90 天」，demo 結果固定；只有「今天登入人數」看真實日期（登入時間本來就是真的）。

`build_home(user, ...)` 是純函式：資料來源都可以從參數塞進來（測試用），沒給就讀預設的 store／session。
"""
from __future__ import annotations

import datetime as _dt
from typing import Any, Callable, Iterable
from urllib.parse import urlencode

from .auth.roles import ROLE_POSTERS, ROLE_VIEW, ROLES, role_name

MAX_TODOS = 5
MAX_NOTICES = 5
KYC_SOON_DAYS = 30
RULES_RECENT_DAYS = 90

FACILITY_LABELS = {"working_capital": "週轉金", "capex": "資本支出"}
CREDIT_STATUS_LABELS = {"draft": "撰寫中", "pending_review": "待審查部審查", "returned": "審查部退件",
                        "approved": "審查部核准", "conditional": "附條件核准"}
WEALTH_STATUS_LABELS = {"draft": "草稿", "pending_review": "待覆核", "approved": "已核准", "returned": "退回"}
CREDIT_DONE = ("approved", "conditional")
# 同一天生效時，最新規定先挑法規、內規（海報分類是「內規與法規」）
CATEGORY_ORDER = {"法規": 0, "內規": 1, "商品": 2, "揭露": 3, "產業": 4, "常見問題": 5}
# 角色 → 看哪些知識庫文件（audience）；管理員看全部
ROLE_AUDIENCE = {"advisor": "advisor", "wealth_supervisor": "advisor", "rm": "rm", "credit_reviewer": "rm",
                 "compliance_officer": "compliance", "compliance_head": "compliance"}


# ---------------------------------------------------------------- 小工具
def _link(path: str, supervisor: bool = False, **params: str) -> str:
    q = {k: v for k, v in params.items() if v}
    if supervisor:
        q["view"] = "supervisor"
    return f"#/{path}" + (f"?{urlencode(q)}" if q else "")


def _module_link(role: str, path: str, **params: str) -> str:
    """模組連結：角色進模組時的視角是 supervisor（財管主管、審查部）就加 view=supervisor。"""
    return _link(path, ROLE_VIEW.get(role) == "supervisor", **params)


def _bar(label: str, value: float, display: str | None = None) -> dict:
    return {"label": label, "value": value, "display": display if display is not None else str(value)}


def _poster(key: str, kind: str, title: str, desc: str, date: str, num: float, unit: str, cap: str,
            bars: list[dict], link: str) -> dict:
    return {"key": key, "kind": kind, "title": title, "desc": desc, "date": date, "num": num, "unit": unit,
            "cap": cap, "bars": bars, "link": link}


def _wan(amount: Any) -> str:
    try:
        v = int(amount) / 10_000
    except (TypeError, ValueError):
        return "—"
    return f"{v:,.0f} 萬" if v == int(v) else f"{v:,.1f} 萬"


def _safe(fn: Callable[[], Any], default: Any) -> Any:
    try:
        return fn()
    except Exception:  # 首頁不能因為某塊資料壞掉而整頁壞（鐵律 19）
        return default


# ---------------------------------------------------------------- 預設資料來源
def _default_wealth():
    from .wealth.store import get_wealth_store
    return get_wealth_store()


def _default_credit():
    from .credit.store import get_credit_store
    return get_credit_store()


def _default_proposals() -> list:
    from .main import sessions
    return list(sessions.proposals())


def _default_kb_docs() -> list:
    from .kb.search import get_kb
    return list(get_kb().documents)


def _default_accounts() -> list[dict]:
    try:
        from .auth.store import list_accounts  # 子代理 ① 的帳號存放；還沒合併時當空清單
    except Exception:
        return []
    return list(list_accounts())


def _default_tool_count() -> int:
    from .tools.registry import load_tools
    return len(load_tools())


def _default_system() -> dict:
    from .cloud.config import load_cloud_settings
    from .config import load_settings
    return {"llm_provider": load_settings().llm_provider, "cloud_mode": load_cloud_settings().mode}


# ---------------------------------------------------------------- 財管：客戶 KYC
def client_rows(ws, client_ids: Iterable[str] | None = None) -> list[dict]:
    """客戶的 KYC 狀態與高齡，算法跟 /api/wealth/clients（main._client_row）一樣，日期用 as_of。"""
    from .wealth.workbench import age_of
    as_of = str(ws.as_of)
    as_of_d = _dt.date.fromisoformat(as_of)
    elderly_age = ws.policy.get("elderly_age", 65)
    wanted = None if client_ids is None else set(client_ids)
    rows = []
    for c in ws.clients():
        if wanted is not None and c["customer_id"] not in wanted:
            continue
        expires = str(c["kyc"]["expires_on"])
        days_left = (_dt.date.fromisoformat(expires) - as_of_d).days
        status = "expired" if days_left < 0 else ("expiring" if days_left <= KYC_SOON_DAYS else "valid")
        age = age_of(c["birth_date"], as_of)
        rows.append({"customer_id": c["customer_id"], "name": c["name"], "age": age,
                     "is_elderly": age >= elderly_age, "kyc_expires_on": expires,
                     "kyc_status": status, "kyc_days_left": days_left})
    return rows


def my_client_ids(ws, user: dict) -> list[str] | None:
    """理專：advisors.json 裡 advisor_id == user_id 的 client_ids；管理員（或其他角色）看全部＝None。"""
    if user.get("role") != "advisor":
        return None
    for a in ws.advisors():
        if a.get("advisor_id") == user.get("user_id"):
            return list(a.get("client_ids") or [])
    return []


def kyc_attention(rows: list[dict]) -> list[dict]:
    """KYC 已過期或 30 天內到期，最急的排前面。"""
    return sorted((r for r in rows if r["kyc_status"] in ("expired", "expiring")),
                  key=lambda r: (r["kyc_days_left"], r["customer_id"]))


# ---------------------------------------------------------------- 授信：案件
def case_rows(cs, proposals: list, rm_id: str | None = None) -> list[dict]:
    """案件清單＋目前狀態（有授信報告就用報告狀態，沒有就用案件資料的 status）。rm_id=None 看全部。"""
    reports = {getattr(p, "case_id", None): p for p in proposals if getattr(p, "kind", "") == "credit"}
    rows = []
    for c in cs.cases():
        if rm_id is not None and c.get("rm_id") != rm_id:
            continue
        r = reports.get(c["case_id"])
        borrower = _safe(lambda: cs.borrower(c["customer_id"]), {}) or {}
        terms = (getattr(r, "results", None) or {}).get("propose_terms") or {} if r is not None else {}
        rows.append({"case_id": c["case_id"], "customer_id": c["customer_id"], "rm_id": c.get("rm_id"),
                     "borrower_name": borrower.get("name") or c["customer_id"],
                     "requested_amount": c.get("requested_amount"), "facility_type": c.get("facility_type"),
                     "status": r.status if r is not None else c.get("status", "draft"),
                     "has_report": r is not None, "report": r,
                     "amount": terms.get("amount") or c.get("requested_amount"),
                     "approval_level": terms.get("approval_level") or "",
                     "submitted_at": (getattr(r, "review", None) or {}).get("submitted_at", "") if r is not None else ""})
    return rows


def case_flags(cs, case_id: str) -> dict:
    from .credit.crossval import cross_validate
    cv = cross_validate(cs, case_id)
    return {"high": int(cv.get("high_count", 0)), "medium": int(cv.get("medium_count", 0))}


def _case_name(r: dict) -> str:
    return f"{r['case_id']} {r['borrower_name']}"


# ---------------------------------------------------------------- 海報
def poster_my_clients(user: dict, ctx: dict) -> dict:
    rows, as_of = ctx["client_rows"], ctx["as_of"]
    need = kyc_attention(rows)
    expired = sum(1 for r in rows if r["kyc_status"] == "expired")
    expiring = sum(1 for r in rows if r["kyc_status"] == "expiring")
    elderly = sum(1 for r in rows if r["is_elderly"])
    valid = sum(1 for r in rows if r["kyc_status"] == "valid")
    bars = [_bar("已過期", expired, f"{expired} 位"), _bar("30 天內到期", expiring, f"{expiring} 位"),
            _bar("高齡客戶", elderly, f"{elderly} 位"), _bar("正常", valid, f"{valid} 位")]
    cap = "KYC 已過期或 30 天內到期"
    if not need:
        return _poster("my_clients", "客戶提醒", "目前沒有 KYC 需要處理的客戶", f"名下 {len(rows)} 位客戶的 KYC 都在有效期間內。",
                       as_of, 0, "位", cap, bars, _module_link(user["role"], "wealth"))
    first = need[0]
    when = (f"已過期 {-first['kyc_days_left']} 天" if first["kyc_status"] == "expired"
            else f"{first['kyc_days_left']} 天後到期")
    return _poster("my_clients", "客戶提醒", f"{len(need)} 位客戶 KYC 已過期或 30 天內到期",
                   f"最急的是{first['name']}，KYC {when}（{first['kyc_expires_on']}），做建議書前要先重新評估。",
                   as_of, len(need), "位", cap, bars,
                   _module_link(user["role"], "wealth", customer=first["customer_id"]))


def poster_proposals(user: dict, ctx: dict) -> dict:
    props, as_of = ctx["wealth_proposals"], ctx["as_of"]
    count = {k: sum(1 for p in props if p.status == k) for k in WEALTH_STATUS_LABELS}
    bars = [_bar(label, count[k], f"{count[k]} 份") for k, label in WEALTH_STATUS_LABELS.items()]
    pending = count["pending_review"]
    cap = "待主管覆核"
    link = _module_link(user["role"], "wealth")
    if not props:
        return _poster("proposals", "建議書進度", "目前沒有建議書", "從財管建議書選一位客戶開始，Agent 會帶你做完整份建議書。",
                       as_of, 0, "份", cap, bars, link)
    desc = f"草稿 {count['draft']} 份、已核准 {count['approved']} 份、退回 {count['returned']} 份。"
    return _poster("proposals", "建議書進度", f"本月 {len(props)} 份建議書，{pending} 份待主管覆核", desc,
                   as_of, pending, "份", cap, bars, link)


def poster_review_queue(user: dict, ctx: dict) -> dict:
    pend = sorted((p for p in ctx["all_wealth_proposals"] if p.status == "pending_review"),
                  key=lambda p: ((getattr(p, "review", None) or {}).get("submitted_at", ""), p.proposal_id))
    as_of = ctx["as_of"]
    elderly_ids = ctx["elderly_ids"]
    with_warn = sum(1 for p in pend if ((getattr(p, "latest_check", None) or {}).get("warn_count") or 0) > 0)
    elderly = sum(1 for p in pend if p.customer_id in elderly_ids)
    bars = [_bar("有 WARN", with_warn, f"{with_warn} 份"), _bar("沒有 WARN", len(pend) - with_warn, f"{len(pend) - with_warn} 份"),
            _bar("高齡客戶", elderly, f"{elderly} 份")]
    cap = "待覆核的建議書"
    if not pend:
        return _poster("review_queue", "待覆核", "目前沒有待覆核的建議書", "理專送出建議書後會出現在這裡。",
                       as_of, 0, "份", cap, bars, _link("wealth", True))
    oldest = pend[0]
    warn = (getattr(oldest, "latest_check", None) or {}).get("warn_count") or 0
    sub = (getattr(oldest, "review", None) or {}).get("submitted_at", "")
    desc = f"理專 {oldest.advisor_name}" + (f"於 {sub} 送出" if sub else "送出") + f"，合規檢查 WARN {warn} 項。"
    return _poster("review_queue", "待覆核", f"{oldest.client_name}的建議書等你覆核", desc,
                   as_of, len(pend), "份", cap, bars, _link("wealth", True, customer=oldest.customer_id))


def poster_my_cases(user: dict, ctx: dict) -> dict:
    rows, as_of = ctx["my_case_rows"], ctx["credit_as_of"]
    active = [r for r in rows if r["status"] not in CREDIT_DONE]
    bars = [_bar(label, n, f"{n} 件") for label, n in
            ((CREDIT_STATUS_LABELS[k], sum(1 for r in rows if r["status"] == k)) for k in
             ("draft", "pending_review", "returned", "approved"))]
    cap = "進行中的授信案件"
    if not active:
        return _poster("my_cases", "授信案件", "目前沒有進行中的授信案件", "新案件進來後會出現在這裡。",
                       as_of, 0, "件", cap, bars, _module_link(user["role"], "credit"))
    order = {"returned": 0, "draft": 1, "pending_review": 2}
    first = sorted(active, key=lambda r: (order.get(r["status"], 3), r["case_id"]))[0]
    what = {"returned": "被審查部退件，待修改", "draft": "待完成報告", "pending_review": "待審查部審查"}.get(first["status"], "處理中")
    title = f"{_case_name(first)} {FACILITY_LABELS.get(first['facility_type'], '')} {_wan(first['requested_amount'])}{what}"
    return _poster("my_cases", "授信案件", " ".join(title.split()), f"你名下有 {len(active)} 件案件在進行中。",
                   as_of, len(active), "件", cap, bars, _module_link(user["role"], "credit", case=first["case_id"]))


def poster_flags(user: dict, ctx: dict) -> dict:
    rows, as_of = ctx["flag_case_rows"], ctx["credit_as_of"]
    flagged = [(r, ctx["flags"].get(r["case_id"]) or {"high": 0, "medium": 0}) for r in rows]
    with_high = [(r, f) for r, f in flagged if f["high"] > 0]
    total_high = sum(f["high"] for _, f in flagged)
    top = sorted(((r, f) for r, f in flagged if f["high"] or f["medium"]),
                 key=lambda x: (-x[1]["high"], -x[1]["medium"], x[0]["case_id"]))[:4]
    bars = [_bar(r["case_id"], f["high"] + f["medium"], f"high {f['high']}・medium {f['medium']}") for r, f in top]
    cap = "交叉驗證 high 疑點"
    if not with_high:
        return _poster("flags", "交叉驗證", "目前沒有案件有 high 疑點", "財報、401 與往來資料的交叉比對沒有嚴重落差。",
                       as_of, 0, "項", cap, bars, _module_link(user["role"], "credit"))
    first = sorted(with_high, key=lambda x: (-x[1]["high"], x[0]["case_id"]))[0][0]
    desc = f"最多的是 {_case_name(first)}；疑點只列比對數字，要由 RM 查證後寫進報告。"
    return _poster("flags", "交叉驗證", f"{len(with_high)} 件案件有 high 疑點", desc,
                   as_of, total_high, "項", cap, bars, _module_link(user["role"], "credit", case=first["case_id"]))


def poster_credit_queue(user: dict, ctx: dict) -> dict:
    pend = sorted((r for r in ctx["all_case_rows"] if r["status"] == "pending_review"),
                  key=lambda r: (r["submitted_at"], r["case_id"]))
    as_of = ctx["credit_as_of"]
    levels: dict[str, int] = {}
    for r in pend:
        lv = r["approval_level"] or "未定"
        levels[lv] = levels.get(lv, 0) + 1
    bars = [_bar(lv, n, f"{n} 件") for lv, n in sorted(levels.items(), key=lambda x: (-x[1], x[0]))][:4]
    cap = "待審查部審查"
    if not pend:
        return _poster("credit_queue", "待審案件", "目前沒有待審查的授信案", "RM 送審後會出現在這裡。",
                       as_of, 0, "件", cap, bars, _link("credit", True))
    first = pend[0]
    desc = f"最早送審的是 {_case_name(first)}，建議額度 {_wan(first['amount'])}。"
    return _poster("credit_queue", "待審案件", f"{len(pend)} 件授信案待審查部審查", desc,
                   as_of, len(pend), "件", cap, bars, _link("credit", True, case=first["case_id"]))


def poster_latest_rules(user: dict, ctx: dict) -> dict:
    docs, as_of = ctx["role_docs"], ctx["as_of"]
    since = (_dt.date.fromisoformat(as_of) - _dt.timedelta(days=RULES_RECENT_DAYS)).isoformat()
    recent = [d for d in docs if since <= d.effective_date <= as_of]
    by_cat: dict[str, int] = {}
    for d in recent:
        by_cat[d.category] = by_cat.get(d.category, 0) + 1
    bars = [_bar(c, n, f"{n} 份") for c, n in sorted(by_cat.items(), key=lambda x: (-x[1], CATEGORY_ORDER.get(x[0], 9)))][:4]
    cap = f"近 {RULES_RECENT_DAYS} 天生效的文件"
    if not docs:
        return _poster("latest_rules", "內規與法規", "目前沒有知識庫文件", "知識庫載入後會顯示最新生效的內規與法規。",
                       as_of, 0, "份", cap, bars, _link("kb"))
    top = docs[0]
    return _poster("latest_rules", "內規與法規", top.title,
                   f"{top.category}・{top.effective_date} 生效；近 {RULES_RECENT_DAYS} 天共有 {len(recent)} 份文件生效。",
                   top.effective_date, len(recent), "份", cap, bars, _link("kb", doc=top.doc_id))


def poster_system(user: dict, ctx: dict) -> dict:
    accounts, sysinfo, today = ctx["accounts"], ctx["system"], ctx["today"]
    logged = sum(1 for a in accounts if any(_login_date(x) == today for x in (a.get("logins") or [])))
    bars = [_bar("LLM 供應商", 0, sysinfo.get("llm_provider", "—")), _bar("AWS 模式", 0, sysinfo.get("cloud_mode", "—")),
            _bar("知識庫文件", ctx["kb_count"], f"{ctx['kb_count']} 份"), _bar("工具", ctx["tool_count"], f"{ctx['tool_count']} 個")]
    cap = "今天登入人數"
    link = _link("admin/users")
    if not accounts:
        return _poster("system", "系統概況", "目前沒有帳號資料", "帳號系統載入後會顯示帳號數與今天登入人數。",
                       ctx["as_of"], 0, "人", cap, bars, link)
    default_pw = sum(1 for a in accounts if not a.get("pw_changed_at"))
    return _poster("system", "系統概況", f"{len(accounts)} 個帳號，今天 {logged} 人登入",
                   f"還有 {default_pw} 個帳號在用預設密碼。", today, logged, "人", cap, bars, link)


POSTERS: dict[str, Callable[[dict, dict], dict]] = {
    "my_clients": poster_my_clients, "proposals": poster_proposals, "review_queue": poster_review_queue,
    "my_cases": poster_my_cases, "flags": poster_flags, "credit_queue": poster_credit_queue,
    "latest_rules": poster_latest_rules, "system": poster_system,
}
POSTER_FALLBACK = {  # 算的過程出錯時的替代（標題、單位、分類、模組）
    "my_clients": ("客戶提醒", "目前沒有 KYC 需要處理的客戶", "位", "wealth"),
    "proposals": ("建議書進度", "目前沒有建議書", "份", "wealth"),
    "review_queue": ("待覆核", "目前沒有待覆核的建議書", "份", "wealth"),
    "my_cases": ("授信案件", "目前沒有進行中的授信案件", "件", "credit"),
    "flags": ("交叉驗證", "目前沒有案件有 high 疑點", "項", "credit"),
    "credit_queue": ("待審案件", "目前沒有待審查的授信案", "件", "credit"),
    "latest_rules": ("內規與法規", "目前沒有知識庫文件", "份", "kb"),
    "system": ("系統概況", "目前沒有帳號資料", "人", "admin/users"),
}


# ---------------------------------------------------------------- 流程 C 法遵檢核（README 15、變更文件第 19 節）
CP_QUEUE = ("pending", "ai_done")          # 待審文件：待審、AI 初審完成（還沒送核決）
COMPLIANCE_TODO_ROLES = ("compliance_officer", "compliance_head")


def _default_compliance():
    from .compliance.store import get_store
    return get_store()


def _cp_link(**params: str) -> str:
    return _link("compliance", False, **params)


def poster_review_queue_cp(user: dict, ctx: dict) -> dict:
    cases = [c for c in (ctx.get("cp_cases") or []) if c.status in CP_QUEUE]
    as_of = ctx["as_of"]
    by_dept: dict[str, int] = {}
    for c in cases:
        by_dept[c.submitter_dept or "未填"] = by_dept.get(c.submitter_dept or "未填", 0) + 1
    bars = [_bar(d, n, f"{n} 件") for d, n in sorted(by_dept.items(), key=lambda x: (-x[1], x[0]))][:4]
    cap = "待審文件"
    if not cases:
        return _poster("review_queue_cp", "文件審查", "目前沒有待審的文件", "各單位送審宣傳文件後會出現在這裡。",
                       as_of, 0, "件", cap, bars, _cp_link(tab="review"))
    first = sorted(cases, key=lambda c: (c.submitted_on or "", c.case_id))[0]
    return _poster("review_queue_cp", "文件審查", f"{len(cases)} 件文件待審",
                   f"最早送審的是 {first.case_id} {first.title}（{first.submitter_dept}），按「AI 初審」開始。",
                   as_of, len(cases), "件", cap, bars, _cp_link(tab="review", case=first.case_id))


def poster_reg_updates(user: dict, ctx: dict) -> dict:
    regs = [r for r in (ctx.get("cp_regs") or []) if r.impact is None and r.status == "new"]
    as_of = ctx["as_of"]
    by_src: dict[str, int] = {}
    for r in regs:
        by_src[r.source or "其他"] = by_src.get(r.source or "其他", 0) + 1
    bars = [_bar(s, n, f"{n} 則") for s, n in sorted(by_src.items(), key=lambda x: (-x[1], x[0]))][:4]
    cap = "未分析的法規異動"
    if not regs:
        return _poster("reg_updates", "法規異動", "目前沒有未分析的法規異動", "新的法規、函令、草案進來後會出現在這裡。",
                       as_of, 0, "則", cap, bars, _cp_link(tab="reg"))
    first = sorted(regs, key=lambda r: (r.date or "", r.reg_id), reverse=True)[0]
    return _poster("reg_updates", "法規異動", f"{len(regs)} 則法規異動還沒分析",
                   f"最新的是 {first.reg_id}（{first.source}）{first.title}。", first.date or as_of, len(regs), "則", cap,
                   bars, _cp_link(tab="reg", reg=first.reg_id))


def poster_opinion_pending(user: dict, ctx: dict) -> dict:
    cases = [c for c in (ctx.get("cp_cases") or []) if c.status == "awaiting_sign"]
    as_of = ctx["as_of"]
    by_concl: dict[str, int] = {}
    for c in cases:
        label = c.opinion.public().get("chosen_label") or "未選"
        by_concl[label] = by_concl.get(label, 0) + 1
    bars = [_bar(k, n, f"{n} 件") for k, n in sorted(by_concl.items(), key=lambda x: (-x[1], x[0]))][:4]
    cap = "待核決的法遵審查意見書"
    if not cases:
        return _poster("opinion_pending", "待核決", "目前沒有待核決的意見書", "法遵專員送主管核決後會出現在這裡。",
                       as_of, 0, "件", cap, bars, _cp_link(tab="review"))
    first = sorted(cases, key=lambda c: c.case_id)[0]
    return _poster("opinion_pending", "待核決", f"{first.case_id} {first.title}等你核決",
                   f"法遵人員選的結論：{first.opinion.public().get('chosen_label') or '—'}；共 {len(cases)} 件待核決。",
                   as_of, len(cases), "件", cap, bars, _cp_link(tab="review", case=first.case_id))


POSTERS.update({"review_queue_cp": poster_review_queue_cp, "reg_updates": poster_reg_updates,
                "opinion_pending": poster_opinion_pending})
POSTER_FALLBACK.update({
    "review_queue_cp": ("文件審查", "目前沒有待審的文件", "件", "compliance"),
    "reg_updates": ("法規異動", "目前沒有未分析的法規異動", "則", "compliance"),
    "opinion_pending": ("待核決", "目前沒有待核決的意見書", "件", "compliance"),
})


# 流程 F 客服品質（README 第 18 節）：海報與待辦由 api_service_qa 用程式算（不呼叫模型，鐵律 19）
def _sqa(name: str):
    def call(user: dict, ctx: dict) -> dict:
        from . import api_service_qa
        return getattr(api_service_qa, name)(user, ctx)
    return call


POSTERS.update({"callbacks": _sqa("poster_callbacks"), "qa_summary": _sqa("poster_qa_summary")})


# 流程 E 投研報告（README 第 17 節）：海報由 api_research 用程式算
def _rs(key: str):
    def call(user: dict, ctx: dict) -> dict:
        from . import api_research
        return api_research.home_posters(user)[key]
    return call


POSTERS.update({k: _rs(k) for k in ("market_moves", "report_status", "report_pending")})


# 流程 D 行銷企劃（README 第 16 節）：海報由 api_marketing 用程式算
def _mk(key: str):
    def call(user: dict, ctx: dict) -> dict:
        from . import api_marketing
        return api_marketing.home_posters(user)[key]
    return call


POSTERS.update({k: _mk(k) for k in ("opportunities", "campaigns_running", "plan_pending")})
try:
    from .api_service_qa import POSTER_FALLBACK as _SQA_FALLBACK
    POSTER_FALLBACK.update(_SQA_FALLBACK)
except Exception:  # noqa: BLE001  首頁不能因為某個模組壞掉而失敗
    pass


def _compliance_todos(user: dict, ctx: dict) -> list[dict]:
    """法遵專員：待審案件；法遵主管（與管理員）：待核決；通報單的負責單位待辦：該單位的角色看得到，管理員看全部。"""
    role = user.get("role")
    out: list[dict] = []
    cases = ctx.get("cp_cases") or []
    if role == "compliance_officer":
        for c in sorted((c for c in cases if c.status in CP_QUEUE), key=lambda c: (c.submitted_on or "", c.case_id)):
            what = "待 AI 初審" if c.status == "pending" else "AI 初審完成，待逐條處理"
            out.append({"title": f"{c.case_id} {c.title}", "sub": f"{c.submitter_dept}・{what}",
                        "link": _cp_link(tab="review", case=c.case_id)})
    if role in ("compliance_head", "admin"):
        for c in sorted((c for c in cases if c.status == "awaiting_sign"), key=lambda c: c.case_id):
            out.append({"title": f"{c.case_id} {c.title} 待核決",
                        "sub": f"結論：{c.opinion.public().get('chosen_label') or '—'}",
                        "link": _cp_link(tab="review", case=c.case_id)})
    dept = ROLES.get(role or "", {}).get("dept")
    for n in ctx.get("cp_notices") or []:
        for item in n.items:
            if role == "admin" or (dept and item.get("dept") == dept and role not in COMPLIANCE_TODO_ROLES):
                out.append({"title": f"{n.notice_id} {item.get('dept')} 修訂內規",
                            "sub": f"{n.title}・{item.get('due')} 前・{len(item.get('ob_ids') or [])} 項",
                            "link": _cp_link(tab="reg", reg=n.reg_id)})
    return out


def _login_date(entry: Any) -> str:
    ts = entry.get("ts") if isinstance(entry, dict) else entry
    if isinstance(ts, (int, float)):
        return _dt.datetime.fromtimestamp(ts).date().isoformat()
    return str(ts or "")[:10]


def _empty_poster(key: str, role: str, as_of: str) -> dict:
    kind, title, unit, path = POSTER_FALLBACK.get(key, ("", "目前沒有資料", "", ""))
    return _poster(key, kind, title, "", as_of, 0, unit, "", [], _module_link(role, path) if path else "")


# ---------------------------------------------------------------- 我的待辦
def _todos(user: dict, ctx: dict) -> list[dict]:
    role = user.get("role")
    out: list[dict] = []
    if role == "advisor":
        for p in ctx["wealth_proposals"]:
            if p.status == "returned":
                out.append({"title": f"{p.client_name}的建議書被主管退回",
                            "sub": f"{p.proposal_id}・{(getattr(p, 'review', None) or {}).get('comment', '') or '請看主管意見'}",
                            "link": _module_link(role, "wealth", customer=p.customer_id)})
        for r in kyc_attention(ctx["client_rows"]):
            when = f"已過期 {-r['kyc_days_left']} 天" if r["kyc_status"] == "expired" else f"{r['kyc_days_left']} 天後到期"
            out.append({"title": f"{r['name']} KYC {when}", "sub": f"到期日 {r['kyc_expires_on']}" + ("・高齡客戶" if r["is_elderly"] else ""),
                        "link": _module_link(role, "wealth", customer=r["customer_id"])})
        for p in ctx["wealth_proposals"]:
            if p.status == "draft":
                out.append({"title": f"{p.client_name}的建議書還沒送出", "sub": f"{p.proposal_id}・草稿",
                            "link": _module_link(role, "wealth", customer=p.customer_id)})
        from . import api_marketing  # 流程 D：理專的行銷任務
        out += _safe(lambda: api_marketing.advisor_todos(user), [])
    elif role == "wealth_supervisor":
        out += _review_todos(ctx, role)
    elif role == "rm":
        rows = [r for r in ctx["my_case_rows"] if r["status"] not in CREDIT_DONE]
        seen: set[str] = set()
        for r in rows:  # 有 high 審查問題還沒回覆
            rep = r["report"]
            high = _safe(lambda: rep.unanswered_high(), []) if rep is not None else []
            if high:
                seen.add(r["case_id"])
                out.append({"title": f"{_case_name(r)} 有 {len(high)} 題 high 審查問題未回覆",
                            "sub": "AI 審查員提問・回覆後才能送審", "link": _module_link(role, "credit", case=r["case_id"])})
        for r in rows:  # 缺件
            missing = ctx["missing_docs"].get(r["case_id"]) or []
            if missing and r["case_id"] not in seen:
                seen.add(r["case_id"])
                out.append({"title": f"{_case_name(r)} 缺 {len(missing)} 份文件",
                            "sub": "缺：" + "、".join(missing[:3]), "link": _module_link(role, "credit", case=r["case_id"])})
        order = {"returned": 0, "draft": 1, "pending_review": 2}
        for r in sorted(rows, key=lambda r: (order.get(r["status"], 3), r["case_id"])):  # 進行中
            if r["case_id"] in seen:
                continue
            out.append({"title": f"{_case_name(r)} {CREDIT_STATUS_LABELS.get(r['status'], r['status'])}",
                        "sub": f"{FACILITY_LABELS.get(r['facility_type'], '')} {_wan(r['requested_amount'])}".strip(),
                        "link": _module_link(role, "credit", case=r["case_id"])})
    elif role == "credit_reviewer":
        out += _credit_queue_todos(ctx, role)
    elif role == "service_supervisor":
        from .api_service_qa import home_todos
        out += home_todos(user)
    elif role == "admin":
        default_pw = [a for a in ctx["accounts"] if not a.get("pw_changed_at")]
        if default_pw:
            names = "、".join(str(a.get("name") or a.get("user_id")) for a in default_pw[:3])
            out.append({"title": f"{len(default_pw)} 個帳號還在用預設密碼", "sub": names + ("…" if len(default_pw) > 3 else ""),
                        "link": _link("admin/users")})
        pend_w = sum(1 for p in ctx["all_wealth_proposals"] if p.status == "pending_review")
        if pend_w:
            out.append({"title": f"{pend_w} 份建議書待主管覆核", "sub": "財管主管的待辦", "link": _link("wealth", True)})
        pend_c = sum(1 for r in ctx["all_case_rows"] if r["status"] == "pending_review")
        if pend_c:
            out.append({"title": f"{pend_c} 件授信案待審查部審查", "sub": "審查部的待辦", "link": _link("credit", True)})
        kyc = len(kyc_attention(ctx["client_rows"]))
        if kyc:
            out.append({"title": f"{kyc} 位客戶 KYC 已過期或 30 天內到期", "sub": "理專的待辦", "link": _link("wealth")})
        active = sum(1 for r in ctx["all_case_rows"] if r["status"] not in CREDIT_DONE)
        if active:
            out.append({"title": f"{active} 件授信案件進行中", "sub": "企金 RM 的待辦", "link": _link("credit")})
    return out[:MAX_TODOS]


def _review_todos(ctx: dict, role: str) -> list[dict]:
    pend = sorted((p for p in ctx["all_wealth_proposals"] if p.status == "pending_review"),
                  key=lambda p: ((getattr(p, "review", None) or {}).get("submitted_at", ""), p.proposal_id))
    out = []
    for p in pend:
        sub_at = (getattr(p, "review", None) or {}).get("submitted_at", "")
        warn = (getattr(p, "latest_check", None) or {}).get("warn_count") or 0
        out.append({"title": f"{p.client_name}的建議書待覆核",
                    "sub": "・".join(x for x in (f"理專 {p.advisor_name}", f"送出 {sub_at}" if sub_at else "", f"WARN {warn}") if x),
                    "link": _link("wealth", True, customer=p.customer_id)})
    return out


def _credit_queue_todos(ctx: dict, role: str) -> list[dict]:
    pend = sorted((r for r in ctx["all_case_rows"] if r["status"] == "pending_review"),
                  key=lambda r: (r["submitted_at"], r["case_id"]))
    return [{"title": f"{_case_name(r)} 待審查",
             "sub": "・".join(x for x in (f"建議額度 {_wan(r['amount'])}", r["approval_level"]) if x),
             "link": _link("credit", True, case=r["case_id"])} for r in pend]


# ---------------------------------------------------------------- 組起來
def _sort_docs(docs: list) -> list:
    return sorted(docs, key=lambda d: (_neg_date(d.effective_date), CATEGORY_ORDER.get(d.category, 9), d.doc_id))


def _neg_date(s: str) -> int:
    try:
        return -_dt.date.fromisoformat(str(s)).toordinal()
    except ValueError:
        return 0


def build_home(user: dict, *, wealth=None, credit=None, proposals: list | None = None, kb_docs: list | None = None,
               accounts: list[dict] | None = None, tool_count: int | None = None, system: dict | None = None,
               today: str | None = None, compliance=None) -> dict:
    """GET /api/home 的回應（形狀照 frontend/src/auth/types.ts 的 HomeData）。

    user：{"user_id", "name", "role", "perm"}。其他參數沒給就讀預設的資料來源（測試可以塞假的）。
    不呼叫模型、不連網（鐵律 19）。
    """
    role = user.get("role") if user.get("role") in ROLES else "advisor"
    user = {**user, "role": role}
    ws = wealth if wealth is not None else _safe(_default_wealth, None)
    cs = credit if credit is not None else _safe(_default_credit, None)
    props = proposals if proposals is not None else _safe(_default_proposals, [])
    docs_all = kb_docs if kb_docs is not None else _safe(_default_kb_docs, [])
    accts = accounts if accounts is not None else _safe(_default_accounts, [])
    as_of = str(getattr(ws, "as_of", "") or getattr(cs, "as_of", "") or "2026-11-30")
    credit_as_of = str(getattr(cs, "as_of", "") or as_of)

    keys = ROLE_POSTERS.get(role, ROLE_POSTERS["advisor"])

    ctx: dict[str, Any] = {"as_of": as_of, "credit_as_of": credit_as_of, "accounts": accts,
                           "today": today or _dt.date.today().isoformat()}
    # 財管
    all_rows = _safe(lambda: client_rows(ws), []) if ws is not None else []
    ids = _safe(lambda: my_client_ids(ws, user), []) if ws is not None else []
    ctx["client_rows"] = all_rows if ids is None else [r for r in all_rows if r["customer_id"] in set(ids)]
    ctx["elderly_ids"] = {r["customer_id"] for r in all_rows if r["is_elderly"]}
    wealth_props = [p for p in props if getattr(p, "kind", "") != "credit"]
    ctx["all_wealth_proposals"] = wealth_props
    ctx["wealth_proposals"] = wealth_props if ids is None else [p for p in wealth_props if p.customer_id in set(ids)]
    # 授信
    ctx["all_case_rows"] = _safe(lambda: case_rows(cs, props), []) if cs is not None else []
    ctx["my_case_rows"] = (ctx["all_case_rows"] if role != "rm"
                           else [r for r in ctx["all_case_rows"] if r["rm_id"] == user.get("user_id")])
    ctx["flag_case_rows"] = ctx["my_case_rows"] if role == "rm" else ctx["all_case_rows"]
    ctx["flags"] = {}
    if "flags" in keys and cs is not None:
        ctx["flags"] = {r["case_id"]: _safe(lambda r=r: case_flags(cs, r["case_id"]), {"high": 0, "medium": 0})
                        for r in ctx["flag_case_rows"]}
    ctx["missing_docs"] = {}
    if role == "rm" and cs is not None:
        from .credit.documents import check_documents
        ctx["missing_docs"] = {r["case_id"]: _safe(lambda r=r: [m["name"] for m in check_documents(cs, r["case_id"])["missing"]], [])
                               for r in ctx["my_case_rows"] if r["status"] not in CREDIT_DONE}
    # 知識庫
    audience = ROLE_AUDIENCE.get(role)
    role_docs = [d for d in docs_all if audience is None or audience in (getattr(d, "audience", None) or [])]
    ctx["role_docs"] = _sort_docs(role_docs)
    ctx["kb_count"] = len(docs_all)
    # 法遵（流程 C）：讀不到就當沒有
    cps = compliance if compliance is not None else _safe(_default_compliance, None)
    ctx["cp_cases"] = _safe(lambda: list(cps.cases()), []) if cps is not None else []
    ctx["cp_regs"] = _safe(lambda: list(cps.reg_updates()), []) if cps is not None else []
    ctx["cp_notices"] = _safe(lambda: list(cps.notices), []) if cps is not None else []
    # 系統
    if "system" in keys:
        ctx["tool_count"] = tool_count if tool_count is not None else _safe(_default_tool_count, 0)
        ctx["system"] = system if system is not None else _safe(_default_system, {})

    posters = []
    for key in keys:
        fn = POSTERS.get(key)
        p = _safe(lambda fn=fn: fn(user, ctx), None) if fn else None
        posters.append(p or _empty_poster(key, role, as_of))

    notices = [{"doc_id": d.doc_id, "title": d.title, "effective_date": d.effective_date}
               for d in ctx["role_docs"][:MAX_NOTICES]]
    # 流程 E：已發布的月報加進最新公告（所有角色都看得到，README 17.9），照生效日新到舊
    from . import api_research
    reports = [{k: r[k] for k in ("doc_id", "title", "effective_date")} for r in _safe(api_research.announcements, [])]
    merged = reports + [n for n in notices if n["doc_id"] not in {r["doc_id"] for r in reports}]
    notices = sorted(merged, key=lambda n: str(n.get("effective_date") or ""), reverse=True)[:MAX_NOTICES]  # 同一天時月報在前（穩定排序）
    return {"greeting_name": user.get("name") or role_name(role), "role": role, "posters": posters,
            "todos": (_safe(lambda: _todos(user, ctx), []) + _safe(lambda: _compliance_todos(user, ctx), []))[:MAX_TODOS],
            "notices": notices}
