"""Agent 工具。每個工具回 {say: 白話摘要, data: 給模型的資料, view?: 要切到的分頁, confirm?: 待確認動作}。
寫入動作不在這裡執行，只回 confirm，由使用者按確認後走 service。"""
from __future__ import annotations

import re
from typing import Any, Callable

from .. import service, state
from ..engine import store
from ..engine.text import clean_text, ntd, wan
from ..kb import search as kb
from ..llm.types import ToolSpec
from ..state import STAGES, ActionError

Handler = Callable[[str, dict], dict]
TOOLS: dict[str, tuple[ToolSpec, Handler, tuple[str, ...]]] = {}


def tool(name: str, desc: str, props: dict | None = None, required: list[str] | None = None, roles=("customer",)):
    def deco(fn: Handler):
        TOOLS[name] = (ToolSpec(name, desc, {"type": "object", "properties": props or {}, "required": required or []}), fn, roles)
        return fn
    return deco


def specs(role: str) -> list[ToolSpec]:
    return [t[0] for t in TOOLS.values() if role in t[2]]


def run(name: str, args: dict, role: str, case_id: str) -> dict:
    t = TOOLS.get(name)
    if t is None or role not in t[2]:
        return {"say": "這件事我做不到，按「找真人行員」。", "error": True}
    with state.LOCK:
        try:
            out = t[1](case_id, args or {})
            state.save()
            return clean_out(out)
        except service.NeedConfirm as n:
            return {"say": f"要「{n.payload['title']}」嗎？", "confirm": n.payload}
        except (ActionError, KeyError, TypeError, ValueError) as exc:
            return {"say": str(exc) if isinstance(exc, ActionError) else "查不到，按「找真人行員」。", "error": True}


def clean_out(out: dict) -> dict:
    from ..engine.text import clean
    return clean(out)


P_ANSWERS = {"purpose": {"type": "string", "enum": ["working_capital", "capex", "startup", "green"]},
             "amount": {"type": "integer", "description": "新台幣元"}, "industry": {"type": "string"},
             "years": {"type": "integer", "description": "公司成立年數"}, "collateral": {"type": "boolean", "description": "有無擔保品"}}


@tool("save_answers", "把企業主說到的申貸條件記下來（只填他真的說到的），會回下一個要問的問題", P_ANSWERS)
def _save(case_id, a):
    service.save_answers(case_id, a)
    return {"say": service.after_answers(case_id), "data": {"next": service.next_question(case_id)}, "view": "plans"}


@tool("recommend_products", "依條件比對方案")
def _rec(case_id, a):
    q = service.next_question(case_id)
    if q:
        return {"say": service.QUESTION_TEXT[q], "data": {"next": q}}
    r = service.recommend(case_id)
    return {"say": f"有 {len(r)} 個方案適合你：" + "、".join(f"{x['name']}（{x['code']}）" for x in r) if r else
            "目前沒有比對到方案，按「找真人行員」。", "data": r, "view": "plans"}


@tool("estimate_guarantee_cost", "試算某方案的保證成數、保證手續費、月付金、總成本",
      {"code": {"type": "string"}, "amount": {"type": "integer"}, "months": {"type": "integer"}}, roles=("customer", "rm"))
def _est(case_id, a):
    s = state.case(case_id)
    eff = service._case(case_id)[1]
    code = a.get("code") or s["product_code"]
    if not code:
        rec = service.recommend(case_id)
        code = rec[0]["code"] if rec else None
    e = service.estimate(code, a.get("amount") or eff["requested_amount"], a.get("months") or eff["tenor_months"])
    m, f = e["monthly_range"], e["fee_range"]
    txt = f"借 {wan(e['amount'])}、{e['months']} 個月，每月約還 {ntd(m[0])}～{ntd(m[1])}"
    if e["guarantee_ratio"]:
        txt += f"，信保保 {e['guarantee_ratio'] * 10:g} 成，保證手續費約 {ntd(f[0])}～{ntd(f[1])}"
    return {"say": txt + "。", "data": e, "view": "plans"}


@tool("get_product", "查方案內容", {"code": {"type": "string"}}, ["code"], roles=("customer", "rm"))
def _prod(case_id, a):
    p = store.product(a["code"].upper())
    if not p:
        raise ActionError("查不到這個方案，按「找真人行員」。")
    lo, hi = p["rate_range"]
    return {"say": f"{p['name']}（{p['code']}）：{p['plain_summary']}上限 {wan(p['amount_max'])}，最長 {p['tenor_months_max']} 個月，"
                   f"年利率 {lo}%～{hi}%。", "data": p}


@tool("build_document_checklist", "列出這件申請要準備的文件與狀態", roles=("customer", "rm"))
def _docs(case_id, a):
    if not state.case(case_id)["product_code"]:
        raise ActionError("先選方案，我再列出你要準備的文件。")
    c = service.checklist(case_id)
    left = [i for i in c["items"] if i["status"] != "received"]
    say = "文件都齊了。" if not left else f"還差 {len(left)} 份：\n" + "\n".join(f"・{i['todo']}（{i['where']}）" for i in left)
    return {"say": say, "data": c, "view": "docs"}


@tool("run_health_check", "送件前體檢：交叉比對與 5P，列出行員可能會問的事", roles=("customer", "rm"))
def _health(case_id, a):
    s = state.case(case_id)
    if not s["consent"]:
        return {"say": "按「同意查詢聯徵並開始體檢」，我就幫你檢查。", "view": "check"}
    iss = [i for i in service.health(case_id)["issues"] if not i["rm_only"]]
    say = "沒有需要先準備的事。" if not iss else "\n".join(f"・{i['title']}：{i['advice']}" for i in iss[:4])
    return {"say": say, "data": [{k: i[k] for k in ("title", "advice", "why", "light")} for i in iss], "view": "check"}


@tool("get_case_status", "查案件目前進度與待辦", roles=("customer", "rm"))
def _status(case_id, a):
    s = state.case(case_id)
    left = [t["title"] for t in s["todos"] if not t["done"]] if s["stage"] == "supplement" else []
    say = f"目前在「{STAGES[s['stage']]}」。" + ("請你補：\n" + "\n".join(f"・{t}" for t in left) if left else "")
    return {"say": say, "data": {"stage": STAGES[s["stage"]], "todos": left}, "view": "progress"}


@tool("submit_for_review", "把案件送出給行員（需要使用者確認）")
def _submit(case_id, a):
    service.submit(case_id)
    return {"say": ""}


@tool("handoff_to_human", "轉真人行員（需要使用者確認）")
def _handoff(case_id, a):
    service.handoff(case_id)
    return {"say": ""}


# ---------- 行員端 ----------
def _consented(case_id):
    if not state.case(case_id)["consent"]:
        raise ActionError("企業主還沒同意查詢，還不能看分析。")


@tool("list_open_questions", "列出本案待確認問題", roles=("rm",))
def _questions(case_id, a):
    _consented(case_id)
    iss = service.health(case_id)["issues"]
    return {"say": "\n".join(f"・{i['rm_question']}（{i['why']}）" for i in iss) or "沒有待確認問題。",
            "data": [{"question": i["rm_question"], "why": i["why"]} for i in iss]}


@tool("draft_credit_report", "打開徵信報告初稿", roles=("rm",))
def _report(case_id, a):
    _consented(case_id)
    from .. import report
    t = report.base_texts(case_id)
    state.audit(case_id, service.AI, "開啟徵信報告初稿", "財報、401、存摺、聯徵")
    return {"say": t["summary"], "data": t, "view": "report"}


@tool("request_supplement", "退回補件（需要行員確認）。codes 用 D01–D10 或 S01–S10；沒指定就用建議項目",
      {"codes": {"type": "array", "items": {"type": "string"}}, "note": {"type": "string"}}, roles=("rm",))
def _supp(case_id, a):
    _consented(case_id)
    codes = a.get("codes") or [r["code"] for r in service.return_items(case_id) if r["checked"]]
    service.return_case(case_id, codes, a.get("note", ""))
    return {"say": ""}


@tool("send_to_review", "核准送審（需要行員確認）", roles=("rm",))
def _review(case_id, a):
    service.send_to_review(case_id)
    return {"say": ""}


@tool("search_policy", "查授信內規、法規摘要、產業概況，回答要附出處", {"query": {"type": "string"}}, ["query"], roles=("rm",))
def _kb(case_id, a):
    hits = kb.search(a["query"])
    if not hits:
        return {"say": "內規查不到這個問題。", "data": []}
    h = hits[0]
    say = re.sub(r"(?m)^\s*(?:-|\d+\.)\s+", "・", h["text"].replace("**", "")).replace(" high、medium ", "")
    return {"say": say[:400], "data": hits,
            "sources": [{"kind": "kb", "ref": x["doc_id"], "label": f"{x['title']}・{x['heading']}"} for x in hits]}


def snapshot(role: str, case_id: str) -> dict[str, Any]:
    s, eff, b = service._case(case_id)
    d = {"公司": clean_text(b["name"]), "階段": STAGES[s["stage"]], "方案": s["product_code"], "已回答": s["answers"],
         "下一題": service.QUESTION_TEXT.get(service.next_question(case_id) or "", ""), "已同意體檢": s["consent"]}
    if s["product_code"]:
        d |= {"金額": eff["requested_amount"], "期數": eff["tenor_months"]}
    return d
