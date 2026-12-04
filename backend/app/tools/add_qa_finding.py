"""流程 F（F-193）：AI 判讀的發現。一定要附逐字稿裡真的有的原句與時間點（程式驗證，對不上就拒絕，T-HN-122）。
沒有分數參數：AI 不能改分數；只有程式觸發 R-QA05 的段落被確認為不當推銷時，程式才把 R-QA05 判為未通過。"""
from __future__ import annotations

from ..service_qa import engine
from ..service_qa.types import QA_CATEGORIES
from .registry import Tool, ToolContext


def handler(args: dict, ctx: ToolContext) -> dict:
    cid = engine.call_id_of(args, ctx)
    f = engine.add_finding(cid, str(args.get("category") or ""), str(args.get("quote") or ""), args.get("time"),
                           str(args.get("message") or ""))
    c = engine.get_store().call(cid)
    return {"status": "added", "finding": f.public(), "score": c.score,
            "risk": c.risk.public()["level"] if c.risk else None,
            "_events": [{"type": "finding_added", "call_id": cid, "finding": f.public()}]}


TOOL = Tool(
    name="add_qa_finding",
    description=("記下一個 AI 判讀的發現（程式抓不到的：不當推銷話術、問題沒有真的解決、態度、同理）。"
                 "quote 一定要是逐字稿裡一字不差的原句（可以是一句的一部分），time 是那一句的時間（mm:ss）；對不上會被拒絕。"
                 "評語要具體、對事不對人。不能給分數：分數由程式算。"),
    input_schema={"type": "object", "properties": {
        "call_id": {"type": "string", "description": "通話編號，例如 QA-03；沒給就用目前這通"},
        "category": {"type": "string", "enum": list(QA_CATEGORIES),
                     "description": "improper_sales 不當推銷／unresolved 未解決／attitude 態度／empathy 同理／other"},
        "quote": {"type": "string", "description": "逐字稿原句（照抄）"},
        "time": {"type": "string", "description": "原句的時間，例如 02:31"},
        "message": {"type": "string", "description": "一句話說明問題"}},
        "required": ["category", "quote", "time", "message"]},
    requires_confirmation=False, handler=handler,
    summarize=lambda r: f"{r['finding']['finding_id']} {r['finding']['category_label']} {r['finding']['time_label']}"
                        + ("｜確認 R-QA05" if r["finding"]["rule_id"] else ""),
)
