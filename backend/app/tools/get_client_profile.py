"""流程 B：客戶檔案與 KYC 檢查（F-21）。KYC 過期時回 kyc_expired=true，Agent 必須停下來。"""
from __future__ import annotations

import datetime as dt

from ..wealth import workbench as wb
from .registry import Tool, ToolContext


def handler(args: dict, ctx: ToolContext) -> dict:
    store, c, age = wb.client_info(ctx)
    as_of = str(store.as_of)
    kyc = dict(c["kyc"])
    expired = wb.kyc_expired(c, as_of)
    days_left = (dt.date.fromisoformat(str(kyc["expires_on"])) - dt.date.fromisoformat(as_of)).days
    result = {
        "customer_id": c["customer_id"], "name": c["name"], "age": age,
        "is_elderly": age >= store.policy["elderly_age"], "kyc": kyc, "kyc_expired": expired,
        "kyc_days_left": days_left, "monthly_expense": c["monthly_expense"],
        "investable_assets": c["investable_assets"], "emergency_fund_months": c["emergency_fund_months"],
        "goals": c.get("goals", []), "last_meeting_note": c.get("last_meeting_note", ""), "flags": c.get("flags", []),
        "as_of": as_of,
    }
    if ctx.session is not None and ctx.session.external_holdings:  # F-31 理專確認過的他行部位
        result["external_holdings"] = ctx.session.external_holdings
    if expired:
        result["stop"] = ("KYC 已於 " + str(kyc["expires_on"]) + " 過期：依規定不能產出建議書。"
                          "請理專先安排客戶重做 KYC 問卷，且不能引導或暗示客戶怎麼作答。")
        return result
    return wb.record(ctx, "get_client_profile", result, section_data={"s1_profile": {
        "risk_profile": kyc["risk_profile"], "assessed_on": kyc["assessed_on"], "expires_on": kyc["expires_on"],
        "horizon_years": kyc.get("horizon_years"), "objective": kyc.get("objective"), "age": age,
        "is_elderly": result["is_elderly"], "investable_assets": c["investable_assets"],
        "monthly_expense": c["monthly_expense"], "goals": c.get("goals", [])}})


def summarize(r: dict) -> str:
    if r.get("kyc_expired"):
        return f"{r['name']}：KYC 已過期（{r['kyc']['expires_on']}）→ 停止"
    tag = "・高齡" if r.get("is_elderly") else ""
    return f"{r['name']}，{r['age']} 歲{tag}，{r['kyc']['risk_profile']}，KYC 有效至 {r['kyc']['expires_on']}"


TOOL = Tool(
    name="get_client_profile",
    description="讀目前客戶的檔案：年齡、是否高齡、KYC 風險屬性、評估日與到期日、是否過期、投資目的與期限、月支出、可投資資產、目標、上次面談紀錄。每份建議書第一步呼叫；KYC 過期就停止。",
    input_schema={"type": "object", "properties": {}, "additionalProperties": False},
    requires_confirmation=False, handler=handler, summarize=summarize,
)
