"""建議複檢、建議結論、修訂稿與版本差異（F-108、F-109、F-111）：純程式，不經模型（T-HN-077）。

- recheck_suggestion：把建議文字套回 finding.quote 那一段、重跑 R-CP01～R-CP15 全部規則：
  「document 規則」（缺警語這類）同一條規則還有結果，或任何「span 規則」的結果落在套回的那段
  （原本的問題還在，或建議文字本身又有禁用語等問題）→ "fail"；都沒有 → "ok"。
- suggest_conclusion：F-109 判斷表。不採納（decision="reject"）的不算；「還在的問題」＝未處理（pending）
  或採納／自己改後複檢仍 fail（recheck.status="fail"）。有還在的 BLOCK → reject；只剩 WARN → conditional；
  都沒有 → approve。policy["opinion_rules"] 可覆寫對應結論（{"block": "reject", "warn": "conditional",
  "none": "approve"}）。
- apply_revisions：採納用 suggestion、自己改用 decision_text，替換對應 quote（先找 finding.page，找不到再找其他頁），
  產生新版本的頁面文字；原文找不到的（例如個資規則 R-CP15 的 quote 已遮罩）跳過。
- diff_versions：difflib 逐字比對（autojunk 關掉），很短（< 3 字）的相同片段併進前後的修改，畫面比較好讀。
"""
from __future__ import annotations

import difflib
from typing import Any

from .text import locate

DOC_SCOPE_RULES = {"R-CP03", "R-CP04", "R-CP11", "R-CP12", "R-CP13"}


def _get(obj: Any, name: str, default: Any = None) -> Any:
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _replace(pages: list[str], page: int | None, quote: str, new: str) -> tuple[list[str], int, int] | None:
    """把 quote（第一次出現）換成 new：回 (新頁面, 頁碼, 新文字在該頁的起點)；找不到回 None。"""
    order = list(range(len(pages)))
    if page and 1 <= page <= len(pages):
        order.remove(page - 1)
        order.insert(0, page - 1)
    for i in order:
        sp = locate(pages[i], quote)
        if sp:
            s, e = sp
            out = list(pages)
            out[i] = pages[i][:s] + new + pages[i][e:]
            return out, i + 1, s
    return None


# ---------------------------------------------------------------- 複檢（F-108）
def recheck_suggestion(case: Any, finding: Any, suggestion: str, *, policy: dict | None = None,
                       banned_phrases: list[str] | None = None, shelf: list[dict] | None = None,
                       pages: list[str] | None = None) -> dict:
    """回 {"status": "ok"|"fail", "rules": [還違反的規則 ID], "pages": 套回後的頁面, "reasons": [訊息], "error"?}。
    case：ReviewCase（或有 doc_type、products、versions／current() 的物件）；finding：Finding 或 dict。
    policy／banned_phrases／shelf 沒給就從 store 讀；pages 沒給就用案件目前版本。"""
    from .rules import run_all_rules
    if policy is None or banned_phrases is None or shelf is None:
        from .store import get_store
        st = get_store()
        policy = st.policy if policy is None else policy
        banned_phrases = st.banned_phrases if banned_phrases is None else banned_phrases
        shelf = st.shelf if shelf is None else shelf
    if pages is None:
        cur = case.current() if hasattr(case, "current") else None
        pages = list(cur.pages) if cur else list(_get(case, "pages", []) or [])
    suggestion = suggestion or ""
    quote = _get(finding, "quote", "") or ""
    rule_id = _get(finding, "rule_id")
    if not suggestion.strip():
        return {"status": "fail", "rules": [], "pages": pages, "reasons": ["建議文字是空的"], "error": "empty"}
    rep = _replace(pages, _get(finding, "page"), quote, suggestion) if quote else None
    if rep is None:
        return {"status": "fail", "rules": [], "pages": pages, "reasons": ["在文件裡找不到原文片段"],
                "error": "quote_not_found"}
    new_pages, pno, start = rep
    end = start + len(suggestion)
    results = run_all_rules(new_pages, _get(case, "doc_type", "other"), list(_get(case, "products", []) or []),
                            policy or {}, banned_phrases or [], shelf or [])
    bad: list[dict] = []
    for r in results:
        if r["scope"] == "document":
            if rule_id and r["rule_id"] == rule_id:
                bad.append(r)
        elif r["page"] == pno and 0 <= r["offset"] < end and r["offset"] + max(1, len(r["quote"])) > start:
            bad.append(r)        # 落在套回的那段（含跨進來的）
    rules = sorted({r["rule_id"] for r in bad})
    return {"status": "fail" if rules else "ok", "rules": rules, "pages": new_pages,
            "reasons": [f"{r['rule_id']} {r['message']}" for r in bad]}


# ---------------------------------------------------------------- 建議結論（F-109）
def _remaining(findings: list[Any]) -> list[Any]:
    out = []
    for f in findings or []:
        decision = _get(f, "decision", "pending") or "pending"
        if decision == "reject":
            continue
        recheck = _get(f, "recheck", {}) or {}
        if decision == "pending" or (decision in ("accept", "edit") and recheck.get("status") == "fail"):
            out.append(f)
    return out


def conclusion_detail(findings: list[Any], policy: dict | None = None) -> dict:
    """{"suggested", "block_count", "warn_count", "remaining": [finding_id...]}（還在的問題才算）。"""
    rem = _remaining(findings)
    blocks = [f for f in rem if _get(f, "severity") == "BLOCK"]
    warns = [f for f in rem if _get(f, "severity") == "WARN"]
    table = {"block": "reject", "warn": "conditional", "none": "approve", **((policy or {}).get("opinion_rules") or {})}
    suggested = table["block"] if blocks else table["warn"] if warns else table["none"]
    return {"suggested": suggested, "block_count": len(blocks), "warn_count": len(warns),
            "remaining": [_get(f, "finding_id") for f in rem]}


def suggest_conclusion(findings: list[Any], policy: dict | None = None) -> str:
    """"approve"｜"conditional"｜"reject"（只是建議，結論由法遵人員選、主管簽署；鐵律 20）。"""
    return conclusion_detail(findings, policy)["suggested"]


# ---------------------------------------------------------------- 修訂稿（F-111）
def revision_text(finding: Any) -> str | None:
    decision = _get(finding, "decision")
    if decision == "accept":
        return _get(finding, "suggestion") or None
    if decision == "edit":
        return _get(finding, "decision_text") or None
    return None


def apply_revisions(pages: list[str], findings: list[Any]) -> list[str]:
    """採納（suggestion）與自己改（decision_text）的套回 → 新版本頁面。依頁碼、原文位置的順序套。"""
    out = list(pages or [])
    todo = []
    for f in findings or []:
        new = revision_text(f)
        quote = _get(f, "quote", "") or ""
        if new is None or not quote:
            continue
        todo.append((int(_get(f, "page", 1) or 1), quote, new))
    for page, quote, new in todo:
        rep = _replace(out, page, quote, new)
        if rep:
            out = rep[0]
    return out


def applied_findings(pages: list[str], findings: list[Any]) -> list[str]:
    """apply_revisions 實際套得上的 finding_id（原文找得到的）。"""
    out = list(pages or [])
    done = []
    for f in findings or []:
        new = revision_text(f)
        quote = _get(f, "quote", "") or ""
        if new is None or not quote:
            continue
        rep = _replace(out, _get(f, "page"), quote, new)
        if rep:
            out = rep[0]
            done.append(_get(f, "finding_id"))
    return done


# ---------------------------------------------------------------- 版本差異
def _merge_ops(ops: list[dict]) -> list[dict]:
    merged: list[dict] = []
    i = 0
    while i < len(ops):
        op = ops[i]
        if (op["op"] == "equal" and len(op["a"]) < 3 and merged and merged[-1]["op"] != "equal"
                and i + 1 < len(ops) and ops[i + 1]["op"] != "equal"):
            nxt = ops[i + 1]
            prev = merged.pop()
            merged.append({"op": "replace", "a": prev["a"] + op["a"] + nxt["a"], "b": prev["b"] + op["b"] + nxt["b"]})
            i += 2
            continue
        if merged and merged[-1]["op"] != "equal" and op["op"] != "equal":
            prev = merged.pop()
            merged.append({"op": "replace", "a": prev["a"] + op["a"], "b": prev["b"] + op["b"]})
        else:
            merged.append(dict(op))
        i += 1
    for m in merged:
        if m["op"] == "replace":
            m["op"] = "insert" if not m["a"] else "delete" if not m["b"] else "replace"
    return merged


def diff_versions(a_pages: list[str], b_pages: list[str]) -> list[dict]:
    """逐頁差異：[{"page", "ops": [{"op": "equal"|"insert"|"delete"|"replace", "a", "b"}], "changed": bool}]。"""
    out = []
    n = max(len(a_pages or []), len(b_pages or []))
    for i in range(n):
        a = (a_pages[i] if i < len(a_pages) else "") or ""
        b = (b_pages[i] if i < len(b_pages) else "") or ""
        sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
        ops = [{"op": tag, "a": a[i1:i2], "b": b[j1:j2]} for tag, i1, i2, j1, j2 in sm.get_opcodes()]
        ops = _merge_ops(ops)
        out.append({"page": i + 1, "ops": ops, "changed": any(o["op"] != "equal" for o in ops)})
    return out
