"""流程 D：客群建立（F-133）。Agent 只能給結構化條件，人數與輪廓由程式算（鐵律 23：Agent 不能直接挑人）。
存進活動時 D1 會一起重算漏斗與預估（store.set_segment）。"""
from __future__ import annotations

from ..bank.store import BankError
from . import marketing_workbench as mw
from .registry import Tool, ToolContext


def handler(args: dict, ctx: ToolContext) -> dict:
    camp, ex = mw.campaign_of(ctx)
    mw.require_editable(camp)
    conditions = args.get("conditions")
    if not isinstance(conditions, list) or not conditions:
        raise BankError("conditions 要是至少一個條件的清單，例如 [{\"field\": \"age\", \"op\": \"between\", \"value\": [35, 64]}]")
    camp = mw.call(mw.ms().set_segment, camp.campaign_id, conditions)
    seg = camp.segment.public()
    ex.add_facts(seg)
    return {**seg, "_events": [{"type": "segment_updated", "campaign_id": camp.campaign_id, "segment": seg},
                               mw.mark_step(camp, 2)]}


def summarize(r: dict) -> str:
    return f"符合條件 {r.get('count')} 位（" + "、".join(c.get("label", "") for c in r.get("conditions") or []) + "）"


TOOL = Tool(
    name="build_segment",
    description="用結構化條件描述目標客群，程式檢查欄位與運算子並算出人數與輪廓。你不能直接選人或指定客戶。條件格式：[{\"field\": 欄位, \"op\": 運算子, \"value\": 值}]。欄位：age 年齡、segment 示範客群（SG01～SG12）、aum 資產（元）、cash_ratio 現金比例（0～1）、td_maturity_days 最近一筆定存到期天數、td_maturity_months 定存到期月（[\"2027-01\"]）、td_amount 定存金額、risk_profile 風險屬性、kyc_days_left KYC 剩餘天數、held_products 持有商品、max_class_ratio 單一資產類別最高比例、days_since_activity 未往來天數、advisor_id 理專。運算子：eq ne gt gte lt lte between（[下限, 上限]）in not_in。不合法會退回。",
    input_schema={"type": "object", "properties": {
        "conditions": {"type": "array", "items": {"type": "object", "properties": {
            "field": {"type": "string"}, "op": {"type": "string"}, "value": {}}, "required": ["field", "op", "value"]}},
    }, "required": ["conditions"]},
    requires_confirmation=False, handler=handler, summarize=summarize,
)
