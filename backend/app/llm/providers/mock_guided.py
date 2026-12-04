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
    "highlights": ("本月有 {moves} 則顯著變動，要重點談哪些？", []),
    "views": ("請逐類選擇本月觀點，這是研究員的判斷。", []),
    "draft": ("草稿已完成 {sections} 段，是否進入審稿？", ["進入審稿", "先修改段落"]),
    "review": ("審稿員提出 {questions} 則意見，請逐則處理。", []),
    "client": ("客戶版已產生並送法遵檢核。", []),
    "publish": ("是否送研究主管發布？", ["送出", "再檢查一次"]),
}
RECAP["research"] = {
    "highlights": "已選 {picked} 則重點。",
    "views": "觀點已記錄，開始起草。",
    "draft": "草稿進入審稿。",
    "review": "{handled} 則審稿意見已處理。",
    "client": "客戶版與法遵已確認。",
}


def research_answer(text: str, ctx: dict) -> str:
    t = text or ""
    if "觀點" in t:
        return "觀點由研究員逐類決定；變更觀點需附理由與至少 2 個資料依據。"
    if "法遵" in t or "客戶版" in t:
        return "客戶版會拿掉理專面談重點，送法遵核決後才能發布。"
    if "審稿" in t:
        return "審稿員只提問不改稿；高嚴重度意見處理完才能發布。"
    return "已收到問題，請參考目前步驟的內容。"


# ── 客服品質（F-295）──
ASK["service_qa"] = {
    "batch": ("今日 {total} 通通話待品檢，按下一步開始逐通評分與 AI 判讀。", []),
    "pending": ("{pending} 通需處理、{normal} 通正常。從哪一通開始？", []),
    "handle": ("請逐通選擇處理方式。", []),
    "coaching": ("{coach} 張輔導卡已備妥，是否送出輔導？", ["送出", "先修改再送出"]),
    "daily": ("今日摘要如下，確認後完成今日品檢。", []),
}
RECAP["service_qa"] = {
    "batch": "{scored} 通品檢完成，平均 {avg} 分。",
    "pending": "已排定處理順序。",
    "handle": "處理完成：{coach} 通送輔導、{escalate} 件轉法遵。",
    "coaching": "輔導卡 {sent} 張已送出。",
}


def service_qa_answer(text: str, ctx: dict) -> str:
    t = text or ""
    if "分數" in t or "評分" in t:
        return "分數由程式依評分表權重加總，AI 判讀只補充發現，不改分數。"
    if "法遵" in t or "推銷" in t:
        return "有不當推銷或禁用語的通話可轉法遵，送出的逐字稿節錄已遮罩。"
    if "回電" in t:
        return f"客訴風險高的通話列入需回電清單，目前 {ctx.get('callbacks', 0)} 位。"
    return "已收到問題，請參考目前步驟的內容。"
