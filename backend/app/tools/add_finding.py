"""流程 C1：AI 提出語意問題（F-107，鐵律 21）。Agent 提出，**程式驗證**通過才算發現：
1. quote 正規化後在送審文件（目前版本）裡找得到；
2. basis_ids 每個都是**這一輪** search_bank_docs 搜到的段落（session.turn_passages，同 F-13 的出處檢查）；
3. category 在允許清單（types.AI_CATEGORIES）；
4. 跟程式規則已抓到的同一段原文重複 → 合併成一張卡片，標 rule+ai。
驗證失敗回錯誤讓 Agent 修正；同一輪連續失敗第 3 次，把這則意見放進「未驗證的 AI 意見」（case.unverified），不算發現。
AI 的嚴重度最高只到 BLOCK 候選，由法遵人員決定採不採納。
"""
from __future__ import annotations

from ..bank.store import BankError
from ..compliance.types import AI_CATEGORIES, SEVERITIES
from . import _compliance_common as cc
from .registry import Tool, ToolContext

MAX_FAILS = 3


def _overlap(a: str, b: str) -> bool:
    from ..compliance.rules import normalize
    x, y = normalize(a), normalize(b)
    return bool(x and y) and (x in y or y in x)


def _fail(ctx, case, args: dict, error: str) -> dict:
    st = cc.state(ctx)
    st["fail"] = st.get("fail", 0) + 1
    if st["fail"] >= MAX_FAILS:
        st["fail"] = 0
        item = cc.mask_obj({"quote": str(args.get("quote") or ""), "explanation": str(args.get("explanation") or ""),
                            "error": error, "category": args.get("category"), "basis": list(args.get("basis_ids") or [])})
        case.unverified.append(item)
        return {"status": "unverified", "error": error,
                "note": f"驗證連續失敗 {MAX_FAILS} 次：這則意見放進「未驗證的 AI 意見」，不算發現。請繼續下一步，不要再提同一則。",
                "_events": [cc.opinion_event(case)]}
    raise BankError(f"驗證沒過：{error}（第 {st['fail']} 次；連續 {MAX_FAILS} 次會放進未驗證區）")


def handler(args: dict, ctx: ToolContext) -> dict:
    from ..compliance.rules import find_quote
    case = cc.case_of(ctx)
    cc.require_editable(case)
    v = case.current()
    if v is None:
        raise BankError("還沒有文件文字：先呼叫 extract_text")
    quote = str(args.get("quote") or "").strip()
    category = str(args.get("category") or "")
    severity = str(args.get("severity") or "WARN").upper()
    basis = [str(b) for b in (args.get("basis_ids") or []) if str(b).strip()]
    explanation = str(args.get("explanation") or "").strip()
    if category not in AI_CATEGORIES:
        return _fail(ctx, case, args, f"類別「{category}」不在允許清單 {list(AI_CATEGORIES)}")
    if severity not in SEVERITIES:
        return _fail(ctx, case, args, f"嚴重度只能是 {list(SEVERITIES)}")
    if not quote:
        return _fail(ctx, case, args, "一定要附送審文件裡的原文片段（逐字）")
    hit = find_quote(v.pages, quote) or find_quote([cc.mask(p) for p in v.pages], quote)
    if hit is None:
        return _fail(ctx, case, args, f"原文片段「{cc.mask(quote)[:40]}」在文件 v{v.no} 裡找不到；請逐字引用文件原文")
    if not basis:
        return _fail(ctx, case, args, "一定要附依據：這一輪 search_bank_docs 搜到的法規或內規段落 ID；找不到依據就不要提")
    known = getattr(ctx.session, "turn_passages", {}) if ctx.session is not None else {}
    bad = [b for b in basis if b not in known]
    if bad:
        return _fail(ctx, case, args, f"依據 {bad} 不是這一輪 search_bank_docs 搜到的段落；請先搜尋，再用回傳的段落 ID")
    st = cc.state(ctx)
    st["fail"] = 0
    page, original = hit
    message = str(args.get("message") or "").strip() or explanation.split("。")[0][:60]
    events = cc.progress(ctx, cc.C1_STEPS, 5, False)
    dup = next((f for f in case.findings if f.source in ("rule", "rule+ai") and f.page == page and _overlap(f.quote, original)), None)
    if dup is not None:  # 跟規則重複 → 合併成一張卡片
        dup.source = "rule+ai"
        dup.category = dup.category or category
        dup.basis = list(dict.fromkeys(dup.basis + basis))
        dup.explanation = cc.mask((dup.explanation + "\nAI 判讀：" if dup.explanation else "AI 判讀：") + explanation)
        st["ai_added"] = st.get("ai_added", 0) + 1
        cc.update_suggested(case)
        return {"status": "merged", "finding_id": dup.finding_id, "rule_id": dup.rule_id,
                "note": "跟程式規則抓到的同一段重複，已合併成一張卡片（規則＋AI）。",
                "_events": events + cc.finding_events([dup], "finding_updated")}
    from ..compliance.types import Finding
    f = Finding(finding_id=cc._fid(case), source="ai", severity=severity, page=page, quote=cc.mask(original),
                message=cc.mask(message), basis=basis, category=category, explanation=cc.mask(explanation), version=v.no)
    case.findings.append(f)
    st["ai_added"] = st.get("ai_added", 0) + 1
    cc.update_suggested(case)
    return {"status": "verified", "finding_id": f.finding_id, "page": page, "quote": f.quote, "category": category,
            "severity": severity, "basis": basis,
            "checks": {"quote_in_document": True, "basis_from_this_turn": True, "category_allowed": True},
            "_events": events + cc.finding_events([f])}


def summarize(r: dict) -> str:
    if r["status"] == "unverified":
        return f"未驗證（{r['error']}），放進未驗證區"
    if r["status"] == "merged":
        return f"跟規則 {r['rule_id']} 重複，合併成 {r['finding_id']}（規則＋AI）"
    return f"程式驗證通過 ✓ 原文在第 {r['page']} 頁、依據 {'、'.join(r['basis'])} 是這一輪搜到的 → {r['finding_id']}（{r['severity']}）"


TOOL = Tool(
    name="add_finding",
    description="提出一個程式規則沒抓到的語意問題（誤導、隱含保證、不當比較、藉金融教育推銷、對高齡客群不當）。"
                "一定要附：送審文件裡逐字的原文片段（quote）、這一輪 search_bank_docs 搜到的段落 ID（basis_ids）。"
                "程式會驗證，驗不過回錯誤；找不到依據就不要提。規則已抓到的不要重複提。",
    input_schema={"type": "object", "properties": {
        "category": {"type": "string", "enum": list(AI_CATEGORIES)},
        "severity": {"type": "string", "enum": ["BLOCK", "WARN", "INFO"], "description": "AI 最高只到 BLOCK 候選，由法遵人員決定"},
        "page": {"type": "integer", "description": "頁碼（程式會以找到原文的頁為準）"},
        "quote": {"type": "string", "description": "送審文件裡逐字的原文片段"},
        "message": {"type": "string", "description": "一句話說明問題（卡片標題下那句）"},
        "explanation": {"type": "string", "description": "為什麼有問題（看依據時展開）"},
        "basis_ids": {"type": "array", "items": {"type": "string"}, "description": "這一輪 search_bank_docs 搜到的段落 ID"},
    }, "required": ["category", "severity", "quote", "explanation", "basis_ids"]},
    requires_confirmation=False, handler=handler, summarize=summarize,
)
