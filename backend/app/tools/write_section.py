"""寫入文件的文字段落：流程 B 建議書（F-24）與流程 A 授信報告（F-63）共用。寫入前檢查：數字追溯（R-W14／R-C13）、
禁用語（R-W13／R-C14，A 另外擋未遮罩的身分證字號與統編）、引用 ID 存在。沒過就不寫入，把問題回給 Agent 修改（架構鐵律 8）。
理專／RM 在畫面上改字走 PATCH API，用同一個檢查。依 session 文件的 kind 分派。"""
from __future__ import annotations

from ..kb.citations import find_citations
from ..wealth import workbench as wb
from ..credit.report import WRITABLE as CREDIT_WRITABLE
from ..wealth.proposal import WRITABLE
from .registry import Tool, ToolContext


def check_section(p, store, text: str) -> list[dict]:
    from ..wealth.compliance import check_text
    from ..wealth.numbers import untraced_numbers
    problems = []
    for raw in untraced_numbers(text, p.fact_values):
        problems.append({"kind": "number", "rule_id": "R-W14", "text": raw,
                         "message": f"數字「{raw}」在工具結果裡找不到；請改成工具算出來的值或刪掉"})
    protected = any(store.product(i["product_id"]).get("principal_protected")
                    for i in (p.plans.get(p.recommended_plan_id) or {}).get("items", []))
    for f in check_text(text, store.policy, plan_has_principal_protected=protected):
        problems.append({"kind": "phrase", "rule_id": f.get("rule_id", "R-W13"), "text": f.get("evidence", {}).get("phrase", ""),
                         "message": f.get("message", "禁用語")})
    for cid in find_citations(text):
        if cid not in p.citations:
            problems.append({"kind": "citation", "rule_id": "", "text": cid,
                             "message": f"引用 {cid} 不是這份建議書搜過的段落；請先 search_bank_docs 再引用"})
    return problems


NEGATIONS = ("不", "非", "並非", "未", "無法", "不得", "不代表", "不是")


def check_credit_section(r, policy: dict, text: str) -> list[dict]:
    """流程 A 的段落檢查：數字追溯（R-C13）、禁用語與未遮罩個資（R-C14）、引用（同 B）。"""
    from ..credit.masking import UNMASKED_RE
    from ..wealth.numbers import untraced_numbers
    problems = []
    for raw in untraced_numbers(text, r.fact_values):
        problems.append({"kind": "number", "rule_id": "R-C13", "text": raw,
                         "message": f"數字「{raw}」在工具結果裡找不到；請改成工具算出來的值或刪掉"})
    for phrase in policy.get("banned_phrases", []):
        start = text.find(phrase)
        while start >= 0:
            before = text[max(0, start - 4):start]
            if not any(before.endswith(n) for n in NEGATIONS):
                problems.append({"kind": "phrase", "rule_id": "R-C14", "text": phrase,
                                 "message": f"不能寫「{phrase}」：報告只能寫建議，核貸由人決定（鐵律 13）"})
                break
            start = text.find(phrase, start + 1)
    for m in UNMASKED_RE.finditer(text):
        problems.append({"kind": "pii", "rule_id": "R-C14", "text": m.group(0)[:9] + "…",
                         "message": "身分證字號或統編要遮罩（鐵律 16）"})
    for cid in find_citations(text):
        if cid not in r.citations:
            problems.append({"kind": "citation", "rule_id": "", "text": cid,
                             "message": f"引用 {cid} 不是這份報告搜過的段落；請先 search_bank_docs 再引用"})
    return problems


def apply_text(p, store, section_id: str, text: str, addresses: list[str], by: str) -> dict:
    if getattr(p, "kind", "") == "credit":
        if section_id not in CREDIT_WRITABLE:
            return {"status": "rejected", "section_id": section_id,
                    "problems": [{"kind": "section", "rule_id": "", "text": section_id,
                                  "message": f"授信報告沒有可寫的段落 {section_id}；可寫：{'、'.join(CREDIT_WRITABLE)}"}]}
        problems = check_credit_section(p, store.policy, text)
    else:
        problems = check_section(p, store, text)
    section = p.sections[section_id]
    section.check = {"ok": not problems, "problems": problems}
    if problems and by == "agent":
        return {"status": "rejected", "section_id": section_id, "problems": problems}
    section.text, section.addresses, section.updated_by = text, addresses, by
    p.edits_since_check = True
    return {"status": "saved" if not problems else "saved_with_problems", "section_id": section_id,
            "problems": problems}


def handler(args: dict, ctx: ToolContext) -> dict:
    if ctx.session is not None and ctx.session.workflow_id == "credit_memo":
        from ..credit import workbench as cw
        store, _, _ = cw.case_info(ctx)
        r = cw.report(ctx)
        cw.require_editable(r)
        result = apply_text(r, store, args["section_id"], args["text"], args.get("addresses", []), "agent")
        result["_events"] = [cw.updated_event(r, [args["section_id"]])]
        return result
    store, _, _ = wb.client_info(ctx)
    p = wb.proposal(ctx)
    wb.require_editable(p)
    result = apply_text(p, store, args["section_id"], args["text"], args.get("addresses", []), "agent")
    result["_events"] = [wb.updated_event(p, [args["section_id"]])]
    return result


def summarize(r: dict) -> str:
    if r["status"] == "rejected":
        return f"{r['section_id']} 退回：" + "；".join(x["message"] for x in r["problems"][:2])
    return f"{r['section_id']} 已寫入"


TOOL = Tool(
    name="write_section",
    description="把一段文字寫進文件。【流程 A 授信報告】c1_summary 案由摘要、c2_borrower 借戶概況、c3_business 業務與產業、c4_financials 財務分析解讀、c5_relationship 往來實績解讀、c6_findings 每個交叉驗證疑點的查證情形（addresses 填疑點代號，例如 [\"X-01\"]）、c7_need 資金用途合理性、c8_repayment 還款來源、c10_score 綜合評估、c11_risks 風險與減緩措施、c12_terms 條件建議理由、c13_compliance WARN 說明（addresses 填規則 ID）。【流程 B 建議書】section_id：s1_profile 客戶概況、s2_health 健檢發現、s3_goal 目標解讀、s4_plans 建議哪個方案與理由、s5_products 為什麼選這些商品、s6_stress 用白話說明風險、s7_suitability 每個 WARN 的說明（addresses 填規則 ID）、s9_followup 追蹤計畫、client_summary 客戶版白話摘要、talking_points 理專面談重點。文字裡的數字必須來自工具結果；不能有禁用語；引用只能用搜過的段落 ID。沒過會退回並說明原因。",
    input_schema={"type": "object", "properties": {
        "section_id": {"type": "string", "enum": list(WRITABLE) + list(CREDIT_WRITABLE)},
        "text": {"type": "string"},
        "addresses": {"type": "array", "items": {"type": "string"}, "description": "這段說明了哪些 WARN 或疑點，例如 [\"R-W07\"]、[\"X-01\"]"},
    }, "required": ["section_id", "text"]},
    requires_confirmation=False, handler=handler, summarize=summarize,
)
