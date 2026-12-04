"""流程 D：名單篩選與漏斗（F-134，純程式；R-MK01～R-MK06、R-MK09 在 marketing/screening.py）。

回給模型的只有漏斗摘要（每層剔掉幾人、規則 ID、各理專人數），不給整份名單：Agent 不能挑人或要求加回（鐵律 23）。
完整名單與排除清單放在 funnel_updated 事件與 GET /api/marketing/campaigns/{id}。
"""
from __future__ import annotations

from ..bank.store import BankError
from . import marketing_workbench as mw
from .registry import Tool, ToolContext


def handler(args: dict, ctx: ToolContext) -> dict:
    camp, ex = mw.campaign_of(ctx)
    mw.require_editable(camp)
    if not camp.segment.conditions:
        raise BankError("還沒有客群，請先用 build_segment 建立客群條件")
    funnel = mw.call(mw.ms().screen, camp.campaign_id)
    summary = mw.funnel_summary(camp)
    ex.add_facts(summary)
    return {**summary, "_events": [{"type": "funnel_updated", "campaign_id": camp.campaign_id, "funnel": funnel.public()},
                                   mw.mark_step(camp, 3)]}


def summarize(r: dict) -> str:
    steps = "、".join(f"{s.get('rule_id')} −{s.get('removed')}" for s in (r.get("steps") or []) if s.get("rule_id"))
    return f"符合 {r.get('matched')} → 最終名單 {r.get('final')} 位（{steps}）"


TOOL = Tool(
    name="screen_audience",
    description="依名單規則（R-MK01 拒絕行銷、R-MK02 風險屬性不適合、R-MK03 KYC 過期、R-MK05 近 30 天行銷太頻繁 → 剔除；R-MK04 高齡、R-MK06 未同意行銷 → 只限理專通路；R-MK09 理專名單上限 → 排到下一波）逐層篩目前的客群，回傳漏斗與最終人數。純程式，不經模型；被剔除的人你不能加回。",
    input_schema={"type": "object", "properties": {}},
    requires_confirmation=False, handler=handler, summarize=summarize,
)
