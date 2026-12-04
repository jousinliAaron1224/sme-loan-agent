"""流程 C1：廣告規則檢查（F-105）——R-CP01～R-CP15，純程式（`compliance.rules.run_ad_rules`），不經模型（鐵律 20）。
同一份輸入結果固定；Agent 不能改、不能刪規則結果。R-CP08／R-CP09 由 check_product_facts 負責，這裡不重複列。
禁用語用 data/wealth/policy.json 的主清單＋policy_compliance.json 的廣告額外用語（規則程式自己合併）。"""
from __future__ import annotations

from ..bank.store import BankError
from . import _compliance_common as cc
from .check_product_facts import PRODUCT_RULES
from .registry import Tool, ToolContext


def handler(args: dict, ctx: ToolContext) -> dict:
    from ..compliance import rules
    case = cc.case_of(ctx)
    cc.require_editable(case)
    v = case.current()
    if v is None:
        raise BankError("還沒有文件文字：先呼叫 extract_text")
    policy = cc.cp_store().policy
    items = cc.shelf()
    hits = rules.run_ad_rules(v.pages, case.doc_type, list(case.products), policy, cc.banned_phrases(), shelf=items)
    added = cc.replace_rule_findings(case, hits, None, exclude=PRODUCT_RULES)
    case.warnings_check = rules.required_warnings_check(v.pages, case.doc_type, list(case.products), policy, shelf=items)
    cc.update_suggested(case)
    mine = [h for h in hits if h.get("rule_id") not in PRODUCT_RULES]
    rows = [{"finding_id": f.finding_id, "rule_id": f.rule_id, "severity": f.severity, "page": f.page,
             "quote": f.quote, "message": f.message, "scope": h.get("scope", "span"),
             "missing": list((h.get("evidence") or {}).get("missing") or []) if isinstance(h.get("evidence"), dict) else []}
            for f, h in zip(added, mine)]
    missing = [w for w in case.warnings_check if not w.get("ok")]
    result = {"count": len(rows), "block_count": sum(1 for r in rows if r["severity"] == "BLOCK"),
              "warn_count": sum(1 for r in rows if r["severity"] == "WARN"), "results": rows,
              "warnings_check": case.warnings_check, "missing_warnings": [w["text"] for w in missing],
              "note": "程式規則已抓到的不要用 add_finding 重複提；規則沒抓到的語意問題（誤導、隱含保證…）才由你提出。"}
    if not rows:
        result["note"] = "程式規則 0 條命中。規則只看固定用語與格式，語意上的誤導或隱含保證要由你判讀（附原文與依據）。"
    result["_events"] = cc.progress(ctx, cc.C1_STEPS, 3, True) + cc.finding_events(added)
    return result


def summarize(r: dict) -> str:
    if not r["count"]:
        return "程式規則 0 條命中（規則只看固定用語，語意問題交給 AI 判讀）"
    ids = "、".join(dict.fromkeys(x["rule_id"] for x in r["results"]))
    return f"程式規則 BLOCK {r['block_count']}、WARN {r['warn_count']}：{ids}"


TOOL = Tool(
    name="run_ad_rules",
    description="跑廣告規則檢查 R-CP01～R-CP15（保本保證用語、誇大用語、必要警語、績效揭露、個資…），純程式；"
                "回傳每條的 rule_id、嚴重度、頁碼、原文片段、訊息、依據。結果不能改、不能刪；規則已抓到的不要再用 add_finding 提。",
    input_schema={"type": "object", "properties": {}},
    requires_confirmation=False, handler=handler, summarize=summarize,
)
