"""流程 C1：建議改法與複檢（F-108）。Agent 寫建議文字；程式把它套回原段落、重跑 R-CP01～R-CP15
（`compliance.opinion.recheck_suggestion`）→ ✓ 已複檢 或 ⚠ 仍違反 R-CPxx。建議文字也不能有禁用語。
建議只是建議：法遵人員在卡片上按「採納」才會進修訂稿。"""
from __future__ import annotations

from ..bank.store import BankError
from . import _compliance_common as cc
from .registry import Tool, ToolContext

FORBIDDEN_CLAIMS = ("本文件合法", "保證不會被罰", "不會被裁罰")


def handler(args: dict, ctx: ToolContext) -> dict:
    from ..compliance.opinion import recheck_suggestion
    case = cc.case_of(ctx)
    cc.require_editable(case)
    fid = str(args.get("finding_id") or "")
    f = next((x for x in case.findings if x.finding_id == fid), None)
    if f is None:
        raise BankError(f"沒有這個發現事項：{fid}；可用的有 {[x.finding_id for x in case.findings]}")
    text = str(args.get("text") or "").strip()
    if not text:
        raise BankError("建議文字是空的")
    if any(w in text for w in FORBIDDEN_CLAIMS):
        raise BankError("建議文字不能寫「本文件合法」「保證不會被罰」這類保證")
    res = recheck_suggestion(case, f, text)
    f.suggestion = cc.mask(text)
    f.recheck = {"status": res.get("status"), "rules": list(res.get("rules") or [])}
    ok = f.recheck["status"] == "ok"
    return {"finding_id": fid, "status": f.recheck["status"], "rules": f.recheck["rules"],
            "label": "✓ 已複檢" if ok else "⚠ 仍違反 " + "、".join(f.recheck["rules"] or ["規則"]),
            "suggestion": f.suggestion,
            "_events": cc.progress(ctx, cc.C1_STEPS, 6, False) + cc.finding_events([f], "finding_updated")}


def summarize(r: dict) -> str:
    return f"{r['finding_id']} 建議改法 {r['label']}"


TOOL = Tool(
    name="suggest_rewrite",
    description="替一個發現事項寫建議改法（可以直接替換原文片段的完整文字）。程式會套回原段落並重跑全部規則："
                "通過標「✓ 已複檢」，沒通過標「⚠ 仍違反 R-CPxx」。不能出現禁用語，也不能寫「本文件合法」。",
    input_schema={"type": "object", "properties": {
        "finding_id": {"type": "string", "description": "發現事項編號，例如 F-CP001-03"},
        "text": {"type": "string", "description": "建議改成的文字（替換原文片段）"}},
        "required": ["finding_id", "text"]},
    requires_confirmation=False, handler=handler, summarize=summarize,
)
