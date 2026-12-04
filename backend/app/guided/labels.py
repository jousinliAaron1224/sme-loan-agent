"""F-282 中文對照表（README 23.2.3／23.2.4）：步驟標題、工具 → 進度軸名稱與「正在做什麼」。

鐵律 35（變更文件寫 34）：畫面只用這裡的中文；對照表沒有的工具顯示「處理中」，並在 log 記一筆（不顯示英文名稱）。
每個模組子代理只改自己那一段（# ── 模組 ── 之間）。
"""
from __future__ import annotations

import logging

log = logging.getLogger(__name__)

# 步驟：模組 → [(id, 標題)]（變更文件第 7 節）。id 已在用就不改名（CLAUDE.md 第 4 條）。
STEPS: dict[str, list[tuple[str, str]]] = {
    # ── 財管建議書（7.1）──
    "wealth": [
        ("purpose", "面談目的"),
        ("health", "現況健檢"),
        ("plan", "選擇方案"),
        ("compliance", "合規確認"),
        ("proposal", "建議書確認"),
        ("submit", "送主管覆核"),
    ],
    # ── 授信報告（7.2）──
    "credit": [
        ("documents", "文件齊備"),
        ("external", "外部查核"),
        ("doubts", "疑點確認"),
        ("terms", "額度與條件"),
        ("review", "審查員提問"),
        ("submit", "報告確認與送審"),
    ],
    # ── 行銷企劃（7.3）──
    "marketing": [
        ("opportunity", "選擇商機"),
        ("goal", "活動目標"),
        ("audience", "客群與名單"),
        ("copy", "文案"),
        ("approval", "送審"),
        ("dispatch", "派發"),
    ],
    # ── 法遵檢核（7.4）──
    "compliance": [
        ("doc_info", "文件資訊"),
        ("findings", "逐項處理"),
        ("disclaimers", "必要警語與商品核對"),
        ("revision", "修訂稿"),
        ("opinion", "意見書與送核決"),
    ],
    # ── 投研報告（7.5）──
    "research": [
        ("highlights", "本月重點"),
        ("views", "觀點"),
        ("draft", "起草"),
        ("review", "審稿意見"),
        ("client", "客戶版與法遵"),
        ("publish", "送主管發布"),
    ],
    # ── 客服品質（7.6）──
    "service_qa": [
        ("batch", "批次品檢"),
        ("pending", "待處理通話"),
        ("handle", "逐通處理"),
        ("coaching", "輔導卡確認"),
        ("daily", "今日摘要"),
    ],
}

# 工具 → (進度軸名稱, 預設「正在做什麼」)。模組可在自己那段補。
TOOLS: dict[str, tuple[str, str]] = {
    # ── 共用 ──
    "search_bank_docs": ("查詢內規", "搜尋相關規定"),
    "open_bank_doc": ("開啟文件", "開啟規定全文"),
    # ── 財管建議書 ──
    "get_client_profile": ("讀取客戶資料", "讀取 KYC 與基本資料"),
    "get_holdings": ("讀取持有部位", "讀取目前持有商品"),
    "analyze_portfolio": ("現況健檢", "計算風險等級、集中度、費用"),
    "plan_goal": ("目標試算", "試算每月提領與年限"),
    "search_products": ("挑選商品", "篩選符合風險屬性的商品"),
    "build_allocation": ("配置方案", "組合 2～3 個方案"),
    "run_stress_test": ("壓力測試", "以歷史情境測試方案"),
    "write_section": ("撰寫建議書", "撰寫建議書段落"),
    "check_compliance": ("合規檢查", "逐項比對適合度規定"),
    "submit_for_review": ("送主管覆核", "送出覆核"),
    "get_proposal": ("讀取建議書", "讀取目前內容"),
    "transcribe_meeting": ("錄音轉逐字稿", "轉寫面談錄音"),
    "summarize_meeting": ("整理面談重點", "整理目標與 KYC 缺漏"),
    "extract_document": ("判讀文件", "判讀他行對帳單"),
    # ── 授信報告 ──
    "get_credit_case": ("讀取案件", "讀取申請資料"),
    "get_borrower_profile": ("讀取借戶概況", "讀取基本資料與往來"),
    "check_documents": ("檢查文件", "核對應備文件"),
    "get_external_checks": ("外部資料與聯徵", "查詢聯徵、退票、訴訟、裁罰"),
    "analyze_financials": ("財務分析", "計算營收、獲利與償債能力"),
    "analyze_bank_relationship": ("往來實績", "整理存放款與往來紀錄"),
    "cross_validate": ("三流交叉驗證", "比對 401、財報、本行入帳"),
    "estimate_credit_need": ("額度試算", "試算合理週轉金"),
    "evaluate_collateral": ("擔保與信保", "評估擔保品與信保成數"),
    "score_credit": ("5P 與評等", "計算內部評等"),
    "propose_terms": ("條件建議", "擬定額度、期間與承諾條件"),
    "check_credit_compliance": ("授信合規檢查", "逐項比對授信規定"),
    "request_ai_review": ("AI 審查員", "模擬審查部提問"),
    "submit_credit_case": ("送審查部", "送出審查"),
    "update_credit_case": ("更新條件", "記錄調整後的條件"),
    "write_credit_section": ("撰寫報告", "撰寫授信報告段落"),   # 引導頁用（write_section 的授信版名稱）
    # ── 行銷企劃 ──
    # ── 法遵檢核 ──
    # ── 投研報告 ──
    # ── 客服品質 ──
}

UNKNOWN = "處理中"


def step_ids(module: str) -> list[str]:
    return [sid for sid, _ in STEPS[module]]


def step_title(module: str, step_id: str) -> str:
    return dict(STEPS[module]).get(step_id, step_id)


def tool_label(tool: str) -> str:
    """進度軸名稱；沒有對照就回「處理中」並記 log（畫面不出現英文名稱）。"""
    if tool in TOOLS:
        return TOOLS[tool][0]
    log.warning("guided: 工具沒有中文對照：%s", tool)
    return UNKNOWN


def tool_activity(tool: str) -> str:
    return TOOLS.get(tool, (UNKNOWN, UNKNOWN))[1]


def ai_did_line(tool: str, summary: str) -> str:
    """「AI 做了什麼」一行：中文名稱：既有的結果摘要（例「讀取持有部位：5 筆，合計 800 萬元」）。"""
    label = tool_label(tool)
    return f"{label}：{summary}" if summary else label
