"""流程 C2：涵蓋比對（F-114 後半，鐵律 21）＋影響範圍（C2 第 5 步，程式）。

Agent 判斷每條義務在本行內規裡「已涵蓋／部分涵蓋／未涵蓋」，**一定要引用內規段落 ID**；程式驗證 ID 存在於知識庫
而且是 find_related_policies 給這條義務的候選，驗不過的那條拒絕（其他照收）。
之後程式帶出負責單位、算影響度（依未涵蓋數，工程預設）與受影響商品（法規提到配息與本金 → 貨架上
`distribution.may_pay_from_capital=true` 的基金，T-HN-083）。"""
from __future__ import annotations

from ..bank.store import BankError
from ..compliance.types import COVERAGE
from . import _compliance_common as cc
from .registry import Tool, ToolContext

LABEL = {"covered": "已涵蓋", "partial": "部分涵蓋", "missing": "未涵蓋"}
DEFAULT_OWNER = "法令遵循處"


def impact_of(reg) -> str | None:
    cov = [o.coverage for o in reg.obligations]
    if not cov or any(c is None for c in cov):
        return None
    missing, partial = cov.count("missing"), cov.count("partial")
    if missing >= 2:
        return "高"
    if missing == 1 or partial >= 2:
        return "中"
    return "低"


def affected_products(reg) -> list[dict]:
    text = reg.full_text
    if not ("配息" in text and "本金" in text):
        return []
    return [{"product_id": p["product_id"], "name": p["name"], "reason": "會配息且配息來源可能為本金（貨架資料）"}
            for p in cc.shelf() if (p.get("distribution") or {}).get("may_pay_from_capital")]


def handler(args: dict, ctx: ToolContext) -> dict:
    from ..kb.search import get_kb
    reg = cc.reg_of(ctx)
    if reg.status == "noticed":
        raise BankError(f"{reg.reg_id} 已發出通報單，不能再改")
    items = args.get("assessments") or []
    if not isinstance(items, list) or not items:
        raise BankError("assessments 是空的")
    kb = get_kb()
    depts = set(cc.cp_store().departments or [])
    by_id = {o.ob_id: o for o in reg.obligations}
    applied, rejected = [], []
    for it in items:
        it = it if isinstance(it, dict) else {}
        ob = by_id.get(str(it.get("ob_id") or ""))
        if ob is None:
            rejected.append({"ob_id": it.get("ob_id"), "reason": "沒有這條義務"})
            continue
        cov = it.get("coverage")
        refs = [str(r) for r in (it.get("policy_refs") or [])]
        if cov not in COVERAGE:
            rejected.append({"ob_id": ob.ob_id, "reason": f"涵蓋狀態只能是 {list(COVERAGE)}"})
            continue
        if not refs and (cov != "missing" or ob.candidates):
            rejected.append({"ob_id": ob.ob_id, "reason": "一定要引用內規段落 ID（候選裡最接近的那段）"})
            continue
        bad = [r for r in refs if r not in kb.by_id or r not in ob.candidates]
        if bad:
            rejected.append({"ob_id": ob.ob_id, "reason": f"引用 {bad} 不存在或不是這條義務的候選 {ob.candidates}"})
            continue
        if ob.edited_by_human:
            rejected.append({"ob_id": ob.ob_id, "reason": "法遵人員已手動改過這條，Agent 不覆蓋"})
            continue
        ob.coverage, ob.policy_refs, ob.reason = cov, refs, cc.mask(str(it.get("reason") or ""))
        owner = str(it.get("owner_dept") or "")
        if owner in depts:
            ob.owner_dept = owner
        ob.owner_dept = ob.owner_dept or DEFAULT_OWNER
        applied.append(ob)
    if not applied:
        raise BankError("沒有一條通過驗證：" + "；".join(f"{r['ob_id']} {r['reason']}" for r in rejected))
    reg.impact = impact_of(reg)
    reg.affected_products = affected_products(reg)
    if reg.impact is not None and reg.status == "new":
        reg.status = "analyzed"
    stats = reg.public()["coverage_stats"]
    events = cc.progress(ctx, cc.C2_STEPS, 4, True) + cc.progress(ctx, cc.C2_STEPS, 5, True,
                                                                  f"受影響商品 {len(reg.affected_products)} 檔")
    return {"applied": [{"ob_id": o.ob_id, "coverage": o.coverage, "coverage_label": LABEL[o.coverage],
                         "policy_refs": o.policy_refs, "owner_dept": o.owner_dept} for o in applied],
            "rejected": rejected, "coverage_stats": stats, "impact": reg.impact,
            "owners": sorted({o.owner_dept for o in reg.obligations if o.owner_dept}),
            "affected_products": reg.affected_products,
            "_events": events + [cc.reg_event(reg, "coverage_updated")]}


def summarize(r: dict) -> str:
    s = r["coverage_stats"]
    out = f"已涵蓋 {s.get('covered', 0)}、部分 {s.get('partial', 0)}、未涵蓋 {s.get('missing', 0)}；影響度 {r['impact'] or '未定'}"
    if r["affected_products"]:
        out += f"；受影響商品 {len(r['affected_products'])} 檔"
    if r["rejected"]:
        out += f"；拒絕 {len(r['rejected'])} 條（引用不合格）"
    return out


TOOL = Tool(
    name="assess_coverage",
    description="判斷每條義務在本行內規裡的涵蓋程度：covered 已涵蓋／partial 部分涵蓋／missing 未涵蓋，"
                "一定要引用 find_related_policies 給這條義務的候選段落 ID（policy_refs）並寫理由；不確定就標 partial 並寫原因。"
                "可以建議負責單位（owner_dept）。",
    input_schema={"type": "object", "properties": {"assessments": {"type": "array", "items": {"type": "object", "properties": {
        "ob_id": {"type": "string"}, "coverage": {"type": "string", "enum": list(COVERAGE)},
        "policy_refs": {"type": "array", "items": {"type": "string"}}, "reason": {"type": "string"},
        "owner_dept": {"type": "string"}}, "required": ["ob_id", "coverage", "policy_refs", "reason"]}}},
        "required": ["assessments"]},
    requires_confirmation=False, handler=handler, summarize=summarize,
)
