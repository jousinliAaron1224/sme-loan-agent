"""流程 C2：找相關內規（F-114 前半）——純程式，不經模型：
1. 每條義務用知識庫檢索（BM25＋代碼比對，`kb.search`）在「內規」類段落召回候選；
2. 再比對本行義務登錄表（`obligation_registry()`）：摘要相近的既有義務，把它的 policy_refs 與負責單位帶進來。
候選存在 Obligation.candidates；assess_coverage 只能引用候選（鐵律 21）。"""
from __future__ import annotations

from ..bank.store import BankError
from . import _compliance_common as cc
from .registry import Tool, ToolContext

TOP = 3           # 工程預設：每條義務最多幾個 BM25 候選
REG_MIN = 0.25    # 工程預設：義務登錄表摘要相似度門檻（字的二元組重疊比例）


def _bigrams(text: str) -> set[str]:
    t = "".join(ch for ch in (text or "") if not ch.isspace() and ch not in "，。、；：「」（）()")
    return {t[i:i + 2] for i in range(len(t) - 1)}


def similarity(a: str, b: str) -> float:
    x, y = _bigrams(a), _bigrams(b)
    return len(x & y) / min(len(x), len(y)) if x and y else 0.0


def _is_policy(p) -> bool:
    return p.category == "內規" or p.doc_id.startswith("KB-POL")


def handler(args: dict, ctx: ToolContext) -> dict:
    from ..kb.search import get_kb
    reg = cc.reg_of(ctx)
    if not reg.obligations:
        raise BankError("還沒有義務：先呼叫 extract_obligations")
    kb = get_kb()
    registry = cc.cp_store().obligation_registry()
    passages: dict[str, dict] = {}
    rows = []
    for ob in reg.obligations:
        res = kb.search(f"{ob.summary} {ob.quote}", "內規", top_k=TOP)
        pool = res.passages or [kb.by_id[i] for i in res.bm25_hits[:TOP] if i in kb.by_id]
        cands = [p.id for p in pool if _is_policy(p)][:TOP]
        matched = []
        for r in registry:
            score = similarity(ob.summary + ob.quote, f"{r.get('summary', '')}")
            if score >= REG_MIN:
                matched.append((score, r))
        matched.sort(key=lambda x: -x[0])
        for _, r in matched[:2]:
            for ref in r.get("policy_refs") or []:
                if ref in kb.by_id and ref not in cands:
                    cands.append(ref)
        if matched and not ob.edited_by_human:
            ob.owner_dept = ob.owner_dept or matched[0][1].get("owner_dept", "")
        ob.candidates = cands
        for pid in cands:
            passages[pid] = kb.by_id[pid].public()
        rows.append({"ob_id": ob.ob_id, "summary": ob.summary, "candidates": cands,
                     "registry": [{"ob_id": r.get("ob_id"), "summary": r.get("summary"), "owner_dept": r.get("owner_dept")}
                                  for _, r in matched[:2]]})
    return {"obligations": rows, "passages": list(passages.values()),
            "note": "判斷涵蓋程度時只能引用每條義務自己的 candidates 段落 ID。",
            "_events": cc.progress(ctx, cc.C2_STEPS, 3, True) + [cc.reg_event(reg, "obligations_updated")]}


def render_for_model(r: dict) -> str:
    import json
    from .search_bank_docs import render_for_model as docs
    head = {k: v for k, v in r.items() if k != "passages"}
    return json.dumps(head, ensure_ascii=False) + "\n" + docs({"status": "ok" if r["passages"] else "not_found",
                                                               "query": "相關內規", "passages": r["passages"]})


def summarize(r: dict) -> str:
    ids = sorted({c for o in r["obligations"] for c in o["candidates"]})
    return f"{len(r['obligations'])} 條義務找到候選內規段落 {len(ids)} 段：" + "、".join(ids[:6])


TOOL = Tool(
    name="find_related_policies",
    description="（程式）替每條義務召回候選的本行內規段落（知識庫檢索＋義務登錄表），並帶出既有的負責單位。"
                "assess_coverage 只能引用這裡回傳的候選段落 ID。",
    input_schema={"type": "object", "properties": {}},
    requires_confirmation=False, handler=handler, summarize=summarize, render_for_model=render_for_model,
)
