"""流程 C2：內規修訂建議（F-115）——只針對「部分／未涵蓋」的義務產生新舊對照（原條文、建議條文、新增條文）。
只是草稿：建議條文、新增條文用「建議」開頭（沒寫程式補上）；原條文要在這條義務引用的內規段落裡找得到（鐵律 21）。"""
from __future__ import annotations

from ..bank.store import BankError
from . import _compliance_common as cc
from .registry import Tool, ToolContext


def _draft(text: str) -> str:
    text = (text or "").strip()
    return text if not text or text.startswith("建議") else "建議" + ("：" if not text.startswith(("：", ":")) else "") + text


def handler(args: dict, ctx: ToolContext) -> dict:
    from ..compliance.rules import find_quote
    from ..kb.search import get_kb
    reg = cc.reg_of(ctx)
    if reg.status == "noticed":
        raise BankError(f"{reg.reg_id} 已發出通報單，不能再改")
    items = args.get("amendments") or []
    if not isinstance(items, list) or not items:
        raise BankError("amendments 是空的")
    kb = get_kb()
    by_id = {o.ob_id: o for o in reg.obligations}
    done, rejected = [], []
    for it in items:
        it = it if isinstance(it, dict) else {}
        ob = by_id.get(str(it.get("ob_id") or ""))
        if ob is None:
            rejected.append({"ob_id": it.get("ob_id"), "reason": "沒有這條義務"})
            continue
        if ob.coverage not in ("partial", "missing"):
            rejected.append({"ob_id": ob.ob_id, "reason": "只有部分涵蓋或未涵蓋的義務才要修訂建議"})
            continue
        if ob.edited_by_human and ob.amendment:
            rejected.append({"ob_id": ob.ob_id, "reason": "法遵人員已手動改過修訂文字，Agent 不覆蓋"})
            continue
        original = str(it.get("original") or "").strip()
        if original:
            texts = [kb.by_id[r].text for r in ob.policy_refs if r in kb.by_id]
            if find_quote(texts, original) is None:
                rejected.append({"ob_id": ob.ob_id, "reason": f"原條文在引用的內規段落 {ob.policy_refs} 裡找不到"})
                continue
        proposed, added = _draft(str(it.get("proposed") or "")), _draft(str(it.get("added") or ""))
        if not proposed and not added:
            rejected.append({"ob_id": ob.ob_id, "reason": "建議條文與新增條文至少要有一個"})
            continue
        ob.amendment = cc.mask_obj({"original": original, "proposed": proposed, "added": added})
        done.append(ob)
    if not done:
        raise BankError("沒有一條修訂建議通過：" + "；".join(f"{r['ob_id']} {r['reason']}" for r in rejected))
    return {"count": len(done), "rejected": rejected,
            "amendments": [{"ob_id": o.ob_id, **o.amendment} for o in done],
            "note": "修訂建議只是草稿，要法遵人員檢視後按「產生通報單」，由法遵主管確認。",
            "_events": cc.progress(ctx, cc.C2_STEPS, 6, True) + [cc.reg_event(reg, "coverage_updated")]}


def summarize(r: dict) -> str:
    s = f"修訂建議 {r['count']} 條（新舊對照草稿）"
    return s + (f"；拒絕 {len(r['rejected'])} 條" if r["rejected"] else "")


TOOL = Tool(
    name="draft_policy_amendment",
    description="對部分涵蓋或未涵蓋的義務寫內規修訂建議（新舊對照）：original 原條文（要逐字取自引用的內規段落，沒有就留空）、"
                "proposed 建議修正的條文、added 建議新增的條文。都用「建議」開頭，只是草稿。",
    input_schema={"type": "object", "properties": {"amendments": {"type": "array", "items": {"type": "object", "properties": {
        "ob_id": {"type": "string"}, "original": {"type": "string"}, "proposed": {"type": "string"}, "added": {"type": "string"}},
        "required": ["ob_id"]}}}, "required": ["amendments"]},
    requires_confirmation=False, handler=handler, summarize=summarize,
)
