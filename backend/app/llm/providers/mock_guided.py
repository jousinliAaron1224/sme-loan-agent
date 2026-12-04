"""後台引導式工作頁的 mock 文字（README 23.4.2）：步驟間的總結句與 Agent 提問句。離線可跑，不呼叫模型。

每個模組一段（# ── 模組 ── 之間），模組子代理只改自己那段：
- ASK[module][step] = (提問, [選項 2～4 個])：進入這一步時 Agent 的訊息（≤ 60 字，最多一個問題）
- RECAP[module][step] = 樣板字串：按「下一步」後的總結，可用 {欄位} 由 ctx 填（format_map，缺的欄位留空）
- <module>_answer(text, ctx)：行員打字發問時的回答（不推進步驟）
文字照 docs/changes/變更_20261204_文字撰寫規範.md：專業、簡潔，不用「你」「喔」「吧」「！」。
提問與選項的初稿取自變更文件第 7 節「Agent 問」欄。
"""
from __future__ import annotations

ASK: dict[str, dict[str, tuple[str, list[str]]]] = {}
RECAP: dict[str, dict[str, str]] = {}


class _Blank(dict):
    def __missing__(self, key: str) -> str:
        return ""


def say(module: str, step: str, ctx: dict | None = None) -> tuple[str, list[str]]:
    text, options = ASK.get(module, {}).get(step, ("", []))
    return text.format_map(_Blank(ctx or {})), list(options)


def recap(module: str, step: str, ctx: dict | None = None) -> str:
    return RECAP.get(module, {}).get(step, "").format_map(_Blank(ctx or {}))


# ── 財管建議書（F-290）──
ASK["wealth"] = {
    "purpose": ("{name}本次面談的目的？", ["退休提領", "定存到期轉配置", "資產增值", "子女教育金"]),
    "health": ("健檢結果是否列為面談重點？", ["全部列入", "只列紅黃燈"]),
    "plan": ("請選擇採用的方案。", []),
    "compliance": ("合規檢查有項目需補充說明，請逐項確認。", []),
    "proposal": ("建議書是否確認？", ["確認", "修改後確認"]),
    "submit": ("請確認後送主管覆核。", []),
}
RECAP["wealth"] = {}


def wealth_answer(text: str, ctx: dict) -> str:
    return ""


# ── 授信報告（F-291）──
ASK["credit"] = {
    "documents": ("文件已齊全，是否開始分析？", ["開始"]),
    "external": ("外部查核結果如下，請確認。", []),
    "doubts": ("請逐題確認疑點。", []),
    "terms": ("建議額度與承諾條件是否採用？", ["採用", "調整"]),
    "review": ("請逐題回覆審查員提問。", []),
    "submit": ("是否送審查部？", ["送審"]),
}
RECAP["credit"] = {}


def credit_answer(text: str, ctx: dict) -> str:
    return ""


# ── 行銷企劃（F-292）──
ASK["marketing"] = {
    "opportunity": ("AI 找到 {n_opps} 個商機。要從哪個商機開始？", []),
    "goal": ("已依商機預填商品與預算 {budget}。預算與期間是否採用建議值？", ["採用", "調整"]),
    "audience": ("名單 {final} 人，預估轉換 {conv}。名單是否確認？", ["確認", "放寬條件"]),
    "copy": ("各通路文案已完成法遵預檢。要用哪一版當主打？", []),
    "approval": ("法遵結論：{compliance}。主管核准後即可派發。", []),
    "dispatch": ("請確認名單人數、通路與期間後按「派發」。", []),
}
RECAP["marketing"] = {
    "opportunity": "已選定商機「{op}」。",
    "goal": "活動目標已確認，預算 {budget}。",
    "audience": "名單確認 {final} 人（符合條件 {matched} 人）。",
    "copy": "主打通路為{channel}，已送法遵與主管審核。",
    "approval": "法遵與主管審核完成。",
}


def marketing_answer(text: str, ctx: dict) -> str:
    if any(k in text for k in ("排除", "剔除", "名單", "加回")):
        return "名單由程式依規則篩選；拒絕行銷、風險不符、KYC 過期者不能加回。"
    if any(k in text for k in ("預估", "轉換", "回應")):
        return f"預估依歷史回應率與轉換率計算，目前預估轉換 {ctx.get('conv') or '—'}，僅供參考。"
    if any(k in text for k in ("文案", "保本", "警語", "法遵")):
        return "文案寫入時即跑法遵規則預檢；有 BLOCK 的版本不能送審。"
    return "已收到問題，請參考目前步驟的內容。"


# ── 法遵檢核（F-293）──
ASK["compliance"] = {
    "doc_info": ("文件類型是否正確？", ["基金 DM", "社群貼文", "海報", "話術稿"]),
    "findings": ("請逐項處理檢核發現。", []),
    "disclaimers": ("", []),
    "revision": ("修訂稿是否確認？", ["確認"]),
    "opinion": ("是否送法遵主管核決？", ["送出"]),
}
RECAP["compliance"] = {}


def compliance_answer(text: str, ctx: dict) -> str:
    return ""


# ── 投研報告（F-294）──
ASK["research"] = {
    "highlights": ("本月要重點談哪些？", []),
    "views": ("請逐類選擇觀點。", []),
    "draft": ("草稿是否進入審稿？", ["進入審稿"]),
    "review": ("請逐則處理審稿意見。", []),
    "client": ("", []),
    "publish": ("是否送研究主管發布？", ["送出"]),
}
RECAP["research"] = {}


def research_answer(text: str, ctx: dict) -> str:
    return ""


# ── 客服品質（F-295）──
ASK["service_qa"] = {
    "batch": ("", []),
    "pending": ("從哪一通開始？", []),
    "handle": ("請逐項處理。", []),
    "coaching": ("是否送出輔導？", ["送出"]),
    "daily": ("", []),
}
RECAP["service_qa"] = {}


def service_qa_answer(text: str, ctx: dict) -> str:
    return ""
