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
# 句型參數由 credit/guided.py 的 _fmt 帶入；疑點問句與預備回覆在 credit/guided_mock.py
ASK["credit"] = {
    "documents": ("文件已齊全，是否開始分析？", ["開始分析", "查看文件清單"]),
    "documents_missing": ("缺 {n_missing} 份文件（{missing_codes}），流程暫停。是否產生補件通知？", ["產生補件通知", "退回申請"]),
    "external": ("外部查核{ext_result}，是否進入疑點確認？", ["進入疑點確認", "查看查核結果"]),
    "external_stop": ("利害關係人不得承作無擔保授信，請選擇處理方式。", ["改為十足擔保（定存質押）", "退回申請"]),
    "external_rejected": ("借戶為拒絕往來戶，本案不能承作。", ["退回申請", "查看查核結果"]),
    "doubts_none": ("交叉驗證未發現疑點，是否進入額度試算？", ["進入額度試算", "查看分析結果"]),
    "terms": ("建議額度 {amount}、附 {n_commit} 項承諾條件，是否採用？", ["採用", "調整"]),
    "review": ("AI 審查員提出 {n_q} 題（high {n_high} 題），請逐題回覆。", []),
    "submit": ("報告已依回覆更新，合規檢查無 BLOCK。是否送審查部？", ["送審", "再看一次報告"]),
    "compliance_block": ("合規檢查有 BLOCK（{blocks}），請回到額度與條件調整。", ["回到額度與條件", "查看合規結果"]),
    "returned": ("已退回申請，本案不再往下處理。", []),
    "submitted": ("已送審查部，案件狀態：待審查部審查。", []),
}
RECAP["credit"] = {
    "documents": "文件{summary}。",
    "external": "外部查核：{summary}。",
    "doubts": "{summary}。",
    "terms": "{summary}。",
    "review": "審查員提問 {summary}。",
}

CREDIT_ASK = [
    (("額度", "上限", "週轉金"), "建議額度依營運週期試算，週轉金建議上限 {wc_cap}；超過上限 1.5 倍不得承作。"),
    (("利害關係人", "擔保", "定存"), "依 KB-CR-05，本行利害關係人只能承作擔保授信，條件不得優於同類對象。"),
    (("401", "營收", "疑點", "交叉"), "三流交叉驗證比對財報營收、401 銷項與本行入帳，差異超過門檻列為疑點。"),
    (("文件", "補件", "缺"), "應備文件依 KB-CR-03 清單檢查；缺件時流程暫停，可產生補件通知。"),
    (("審查員", "high"), "AI 審查員獨立審查報告；high 問題須由 RM 回覆後才能送審。"),
    (("核決", "層級"), "核決層級依 KB-CR-04 核決權限表，依金額、擔保與評等決定。"),
]


def credit_answer(text: str, ctx: dict) -> str:
    for words, reply in CREDIT_ASK:
        if any(w in text for w in words):
            return reply.format_map(_Blank(ctx or {}))
    return "已收到問題。本案資料與規定請見各步驟的「依據」，目前步驟不變。"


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
    "findings": ("AI 初審發現 {n} 項，BLOCK 先處理。「{quote}」要怎麼處理？", []),
    "disclaimers": ("請核對必要警語與商品資料。", []),
    "revision": ("修訂稿 v{version} 重跑檢查完成，BLOCK {block} 項。", []),
    "opinion": ("建議結論：{suggested}。確認意見書後送法遵主管核決。", []),
}
RECAP["compliance"] = {
    "doc_info": "文件資訊已確認。",
    "findings": "{n} 項發現已逐項處理。",
    "disclaimers": "警語與商品資料已核對。",
    "revision": "修訂稿已確認。",
}


def compliance_answer(text: str, ctx: dict) -> str:
    if any(k in text for k in ("保本", "本金", "保證", "穩穩")):
        return "保本或保證獲利類用語違反廣告規範（R-CP01），需刪除或改寫。"
    if any(k in text for k in ("警語", "配息")):
        return "基金文件須載明標準警語；配息來源可能為本金者須加註於名稱後方。"
    if any(k in text for k in ("結論", "不同意", "建議")):
        return f"建議結論由程式依發現事項計算，目前為{ctx.get('suggested') or '—'}；選不同結論須寫理由。"
    return "已收到問題，請參考目前步驟的內容。"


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
