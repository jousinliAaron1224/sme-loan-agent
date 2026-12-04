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
    "health": ("{health_line}健檢結果是否列為面談重點？", ["全部列入", "只列紅黃燈"]),
    "plan": ("{plan_line}要採用哪個方案？", []),          # 選項由 WealthFlow 依方案卡帶入
    "compliance": ("{compliance_line}", []),               # 句子與選項由 WealthFlow 依合規結果組
    "proposal": ("已依補充說明更新建議書 v{version}，重新檢查 BLOCK {blocks}。建議書是否確認？", ["確認", "修改後確認"]),
    "submit": ("建議書 v{version} 已確認。請核對確認卡後送主管覆核。", []),
}
RECAP["wealth"] = {}

WEALTH_FAQ = (
    (("RR5",), "客戶為穩健型，可承受上限為 RR4；RR5 商品超出風險屬性，依適合度規定不得推介。"),
    (("高齡",), "65 歲以上屬高齡客戶：推介閉鎖期長或提前贖回有損失的商品，需說明並取得客戶確認。"),
    (("KYC",), "KYC 過期時不能產出建議書，需請客戶重做問卷，且不得引導作答。"),
    (("達成率",), "達成率由目標試算換算：可支應年數除以目標年數，上限 100%，非保證結果。"),
    (("BLOCK", "擋"), "BLOCK 項目不能送出；系統會先自動修正，最多 3 輪，仍未通過則由理專決定。"),
)


def wealth_answer(text: str, ctx: dict) -> str:
    for words, reply in WEALTH_FAQ:
        if any(w in text for w in words):
            return reply
    return "已收到問題。目前步驟的數字與依據可在工作頁展開「AI 做了什麼」與「依據」查看。"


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
    "opportunity": ("要從哪個商機開始？", ["自行新增活動"]),
    "goal": ("預算與期間是否採用建議值？", ["採用", "調整"]),
    "audience": ("名單是否確認？", ["確認", "放寬條件"]),
    "copy": ("要用哪一版文案？", []),
    "approval": ("", []),
    "dispatch": ("是否派發？", ["派發"]),
}
RECAP["marketing"] = {}


def marketing_answer(text: str, ctx: dict) -> str:
    return ""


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
