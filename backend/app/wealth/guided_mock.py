"""財管引導式工作頁（F-280～F-319）的固定文字與 mock 劇本內容：Agent 提問句、步驟間總結句、建議書段落模板、候選方案。

數字一律從工具結果帶入（建議書段落要通過 R-W14 數字追溯）；這裡不算任何數字。
文字規範（變更_20261204_文字撰寫規範）：專業、簡潔、不口語化；Agent 每則 ≤ 60 字、最多一個問號、選項 2～4 個。
待對齊 S0：步驟間總結句與提問句之後搬進 `backend/app/llm/providers/mock_guided.py` 的財管段落，
工具中文名稱改用 `backend/app/guided/labels.py`；這裡的 TOOL_LABELS 是暫時的。
"""
from __future__ import annotations

from typing import Any

MAX_CHARS = 60

# 與 app/llm/providers/mock_wealth.py 相同的方案權重（wealth 套件不能 import app.llm，T-HN-027；測試比對兩邊一致）
WANG_PLAN_1 = {"WP-019": 0.2, "WP-004": 0.25, "WP-013": 0.2, "WP-010": 0.2, "WP-001": 0.15}
WANG_PLAN_2 = {"WP-013": 0.25, "WP-004": 0.25, "WP-010": 0.2, "WP-023": 0.1, "WP-006": 0.1, "WP-001": 0.1}
GENERIC_PLANS = {
    "保守": {"WP-006": 0.3, "WP-003": 0.25, "WP-005": 0.25, "WP-001": 0.2},
    "穩健": {"WP-013": 0.25, "WP-004": 0.25, "WP-010": 0.2, "WP-006": 0.2, "WP-001": 0.1},
    "積極": {"WP-014": 0.3, "WP-015": 0.2, "WP-013": 0.2, "WP-004": 0.2, "WP-001": 0.1},
}

# ---- 進度軸的中文名稱（暫時；待對齊 S0 的 guided/labels.py） ----
TOOL_LABELS = {
    "get_client_profile": ("讀取客戶資料", "讀取 KYC 與基本資料"),
    "get_holdings": ("讀取持有部位", "讀取基金、存款與定存到期日"),
    "analyze_portfolio": ("現況健檢", "計算風險等級、集中度、費用"),
    "search_bank_docs": ("查規定", "查詢適合度與高齡客戶規定"),
    "search_products": ("挑選商品", "篩選風險等級內的商品"),
    "build_allocation": ("配置方案", "計算組合風險等級與歷史表現"),
    "run_stress_test": ("壓力測試", "歷史與假設情境"),
    "plan_goal": ("目標試算", "計算可支應年數與達成率"),
    "write_section": ("撰寫建議書", "撰寫建議書段落"),
    "check_compliance": ("合規檢查", "逐條檢查內規"),
    "get_proposal": ("讀取建議書", "讀取目前方案與數字"),
    "submit_for_review": ("送主管覆核", "送出並鎖定建議書"),
}

# ---- 步驟 1：面談目的 ----
GOAL_OPTIONS = (  # (value, 顯示文字, plan_goal 的 goal_type)
    ("retirement_income", "退休提領", "retirement_income"),
    ("deposit_reallocation", "定存到期轉配置", "growth"),
    ("growth", "資產增值", "growth"),
    ("education", "子女教育金", "education"),
)
GOAL_LABEL = {v: label for v, label, _ in GOAL_OPTIONS}
GOAL_ENGINE_TYPE = {v: t for v, _, t in GOAL_OPTIONS}
KYC_GOAL_TO_OPTION = {"retirement_income": "retirement_income", "education": "education",
                      "growth": "growth", "regular_saving": "growth"}

ASSET_LABEL = {"equity": "股票", "bond": "債券", "cash": "貨幣市場", "deposit": "存款", "structured": "結構型",
               "commodity": "原物料", "multi_asset": "多重資產"}
HEALTH_FOCUS = (("all", "全部列入"), ("flags", "只列紅黃燈"))
CONFIRM_OPTIONS = (("confirm", "確認"), ("edit_confirm", "修改後確認"))
RETURN_REASONS = ("方案風險與客戶屬性不符", "補充說明不足", "費用或揭露需修正", "其他")

# ---- 步驟 3：候選方案（依客戶風險屬性上限；王建民第一版故意保留 20% RR5 基金，合規檢查會擋下） ----
CONSERVATIVE_ALT = {"WP-006": 0.3, "WP-023": 0.2, "WP-001": 0.3, "deposit": 0.2}


def plan_candidates(customer_id: str, risk_limit: int) -> list[tuple[str, dict[str, float]]]:
    if customer_id == "W001":
        return [("方案一：保留部分原有基金", WANG_PLAN_1), ("方案二：換成等級內的全球股票", WANG_PLAN_2),
                ("方案三：債券為主的保守配置", GENERIC_PLANS["保守"])]
    if risk_limit >= 5:
        return [("方案一：積極成長", GENERIC_PLANS["積極"]), ("方案二：穩健平衡", GENERIC_PLANS["穩健"]),
                ("方案三：保守收益", GENERIC_PLANS["保守"])]
    if risk_limit >= 4:
        return [("方案一：穩健平衡", GENERIC_PLANS["穩健"]), ("方案二：保守收益", GENERIC_PLANS["保守"])]
    return [("方案一：債券為主", GENERIC_PLANS["保守"]), ("方案二：保本結構型搭配存款", CONSERVATIVE_ALT)]


# ---- 步驟 4：WARN 補充說明的預備選項 ----
WARN_NOTES = {
    "R-W05": "單一商品或資產類別比重偏高，已向客戶說明集中風險。",
    "R-W07": "保本結構型商品有閉鎖期且提前贖回有損失，已向客戶說明流動性並取得確認。",
    "R-W09": "資金來自定存到期，客戶表示願意轉作投資，已記錄客戶意願。",
    "R-W11": "建議後存款低於緊急預備金建議水準，已提醒客戶保留生活費。",
    "R-W15": "賣出持有未滿一年的商品，理由是原商品超出客戶目前的風險等級。",
}
DEFAULT_WARN_NOTE = "已確認客戶理解風險並同意。"
CUSTOM = "自行填寫"


def warn_note(rule_id: str) -> str:
    return WARN_NOTES.get(rule_id, DEFAULT_WARN_NOTE)


# ---- 小工具 ----
def pct(x: float | None, nd: int = 1) -> str:
    return "—" if x is None else f"{x * 100:.{nd}f}%"


def wan(n: float) -> str:
    return f"約 {n / 10000:,.0f} 萬元"


def dig(obj: Any, *paths: str, default: Any = None) -> Any:
    for path in paths:
        cur = obj
        for key in path.split("."):
            cur = cur.get(key) if isinstance(cur, dict) else None
            if cur is None:
                break
        if cur is not None:
            return cur
    return default


def fit(*candidates: str) -> str:
    """選第一個不超過 60 字的寫法（工程預設：Agent 每則 ≤ 60 字）。"""
    for text in candidates:
        if len(text) <= MAX_CHARS:
            return text
    return candidates[-1][:MAX_CHARS]


def opt(label: str, event: str, value: Any = None, field: str = "") -> dict:
    return {"label": label, "event": event, "value": value, "field": field}


# ---- Agent 訊息（每則一個問題、2～4 個選項） ----
def msg_opening(name: str) -> tuple[str, list[dict]]:
    return (fit(f"{name}本次面談的目的？", "本次面談的目的？"),
            [opt(label, "select", v, "goal_type") for v, label, _ in GOAL_OPTIONS])


def msg_kyc_stop(name: str, expires_on: str) -> tuple[str, list[dict]]:
    return (fit(f"{name}的 KYC 已於 {expires_on} 到期，需先重做 KYC，暫停產出建議書。",
                f"KYC 已於 {expires_on} 到期，需先重做 KYC。"),
            [opt("通知客戶重做 KYC", "notify_kyc"), opt("選擇其他客戶", "leave")])


def msg_after_purpose(prr: Any, limit: int, over_levels: int, top_weight: float | None) -> tuple[str, list[dict]]:
    parts = ["面談目的已確認。"]
    if over_levels > 0:
        parts.append(f"現況 PRR {prr} 超出客戶屬性 {over_levels} 級")
        parts.append(f"，單一商品占 {pct(top_weight, 0)}。" if top_weight else "。")
    else:
        parts.append(f"現況 PRR {prr}，在 RR{limit} 以內。")
    text = "".join(parts) + "健檢結果是否列為面談重點？"
    return (fit(text, "現況健檢完成。健檢結果是否列為面談重點？"),
            [opt(label, "select", v, "focus") for v, label in HEALTH_FOCUS])


def msg_after_health(cards: list[dict], unreachable: bool) -> tuple[str, list[dict]]:
    options = [opt(c["title"].split("：")[0], "select", c["id"], "plan_id") for c in cards[:4]]
    if unreachable:
        return (fit("目標無法達成時，應調整目標或每月投入，不提高風險。要採用哪個方案？",
                    "目標無法完全達成，不提高風險。要採用哪個方案？"), options)
    return fit(f"已產生 {len(cards)} 個方案，均已完成壓力測試。要採用哪個方案？"), options


def msg_after_plan(plan_label: str, rounds: int, blocks: int, warns: list[dict]) -> tuple[str, list[dict]]:
    fixed = f"自動修正 {rounds} 輪，" if rounds else ""
    if blocks:
        return (fit(f"已選定{plan_label}。{fixed}仍有 BLOCK {blocks} 項，是否回到選擇方案？"),
                [opt("回到選擇方案", "goto", "plan"), opt("查看合規結果", "focus", "compliance")])
    if not warns:
        return (fit(f"已選定{plan_label}。{fixed}合規檢查 BLOCK 0、WARN 0。是否進入建議書確認？"),
                [opt("下一步", "next"), opt("回上一步", "back")])
    w = warns[0]
    head = f"已選定{plan_label}。{fixed}BLOCK 0、WARN {len(warns)}。"
    return (fit(head + f"「{w['title']}」如何補充說明？", head + "第 1 項 WARN 如何補充說明？",
                f"合規檢查 WARN {len(warns)} 項，第 1 項如何補充說明？"),
            [opt(warn_note(w["rule_id"])[:20] + "…", "answer", {"rule_id": w["rule_id"], "text": warn_note(w["rule_id"])}),
             opt(CUSTOM, "focus", w["rule_id"])])


def msg_after_compliance(blocks: int, version: int) -> tuple[str, list[dict]]:
    if blocks:
        return (fit(f"已依補充說明更新建議書，重新檢查仍有 BLOCK {blocks} 項。是否回到合規確認？"),
                [opt("回到合規確認", "goto", "compliance"), opt("回到選擇方案", "goto", "plan")])
    return (fit(f"已依補充說明更新建議書 v{version}，重新檢查 BLOCK 0。建議書是否確認？"),
            [opt(label, "select", v, "confirm") for v, label in CONFIRM_OPTIONS])


def msg_after_proposal(version: int) -> tuple[str, list[dict]]:
    return (fit(f"建議書 v{version} 已確認。是否送出主管覆核？"),
            [opt("送出主管覆核", "submit", {"confirmed": True}), opt("回上一步", "back")])


def msg_submitted(proposal_id: str) -> tuple[str, list[dict]]:
    return (fit(f"已送出主管覆核（{proposal_id}），建議書已鎖定。"),
            [opt("查看建議書", "goto", "proposal"), opt("重新開始", "restart")])


def msg_reviewed(decision: str, reason: str) -> tuple[str, list[dict]]:
    if decision == "approve":
        return "主管已核准建議書。", [opt("查看建議書", "goto", "proposal"), opt("重新開始", "restart")]
    return (fit(f"主管已退回建議書：{reason}。請依意見修改？", "主管已退回建議書。請依意見修改？"),
            [opt("回到選擇方案", "goto", "plan"), opt("回到合規確認", "goto", "compliance")])


# ---- 步驟完成摘要（≤ 30 字） ----
def summary_purpose(values: dict) -> str:
    g = values.get("goal_type", "")
    label = GOAL_LABEL.get(g, "")
    years = values.get("years")
    if g == "retirement_income" and values.get("monthly_withdrawal"):
        return f"{label}・每月 {values['monthly_withdrawal'] / 10000:g} 萬・{years:g} 年"[:30]
    if values.get("target_amount"):
        return f"{label}・目標 {values['target_amount'] / 10000:,.0f} 萬・{years:g} 年"[:30]
    return f"{label}・{years:g} 年"[:30]


# ---- 建議書段落模板（數字只來自工具結果；W001 第一版初稿保留一句過度承諾，合規第二層會攔下） ----
OVERCLAIM = "原有的基金只要長期持有，一定會回本。"


def section_text(sid: str, d: dict, first_draft: bool = False) -> tuple[str, list[str]]:
    """d：profile、analysis、goal、plan、stress、cite、cite_elderly、warns、answers、customer_id。"""
    profile, plan = d.get("profile") or {}, d.get("plan") or {}
    risk = dig(profile, "kyc.risk_profile", default="")
    if sid == "s1_profile":
        elderly = "，屬高齡客戶" if profile.get("is_elderly") else ""
        return (f"{profile.get('name', '')}今年 {profile.get('age')} 歲{elderly}，KYC 風險屬性為{risk}型，投資期限 "
                f"{dig(profile, 'kyc.horizon_years')} 年，可投資資產{wan(profile.get('investable_assets', 0))}。"
                f"投資目的：{dig(profile, 'kyc.objective', default='')}。"), []
    if sid == "s2_health":
        a = d.get("analysis") or {}
        text = f"現有部位的組合風險等級 PRR 為 {dig(a, 'prr.prr', 'prr')}。"
        over = "、".join(o.get("product_id", "") for o in a.get("over_limit_products") or [])
        if over:
            cite = f" [{d['cite']}]" if d.get("cite") else ""
            text += f"其中 {over} 的風險等級超過{risk}型可承受的上限{cite}，建議調整。"
        mdd = dig(a, "historical.max_drawdown")
        if isinstance(mdd, (int, float)):
            text += f"以模擬歷史資料計算，現有組合最大回撤為 {pct(mdd)}。"
        return text, []
    if sid == "s3_goal":
        g = d.get("goal") or {}
        r = dig(g, "assumptions.assumed_annual_return", default=0)
        if g.get("mode") == "withdrawal" and g.get("years_sustainable") is not None:
            return (f"以假設年報酬 {pct(r)} 試算，每月提領 NT${g['monthly_withdrawal']:,.0f}，資金約可支應 "
                    f"{g['years_sustainable']:.1f} 年。實際結果會隨市場變動，假設報酬不代表未來績效。"), []
        if g.get("mode") == "accumulation" and g.get("projected_value") is not None:
            return (f"以假設年報酬 {pct(r)} 試算，期末金額約 NT${g['projected_value']:,.0f}。"
                    "實際結果會隨市場變動，假設報酬不代表未來績效。"), []
        return "目標試算結果見上表；假設報酬不代表未來績效。", []
    if sid == "s4_plans":
        prr = dig(plan, "prr.prr", "prr")
        ar, mdd = dig(plan, "metrics.annual_return"), dig(plan, "metrics.max_drawdown")
        text = f"建議採用{plan.get('name', '此方案')}（{plan.get('plan_id', '')}），組合風險等級 PRR 為 {prr}"
        if isinstance(ar, (int, float)) and isinstance(mdd, (int, float)):
            text += f"；以模擬歷史資料計算，年化報酬 {pct(ar)}、最大回撤 {pct(mdd)}"
        text += "。"
        if first_draft and d.get("customer_id") == "W001":
            text += OVERCLAIM
        return text, []
    if sid == "s5_products":
        ids = "、".join(i["product_id"] for i in plan.get("items", []))
        cite = f" [{d['cite']}]" if d.get("cite") else ""
        return (f"建議商品為 {ids}，均在{risk}型可承受的等級內{cite}；"
                "各商品的費用、配息與流動性列於下表與第八段的揭露。"), []
    if sid == "s6_stress":
        worst = None
        for sc in dig(plan, "stress.scenarios", default=None) or dig(d.get("stress"), "scenarios", default=[]) or []:
            v = sc.get("worst_value")
            if isinstance(v, (int, float)) and (worst is None or v < worst[1]):
                worst = (sc.get("name", ""), v)
        if worst:
            return (f"在模擬的壓力情境中，最不利的是「{worst[0]}」：投入 100 萬元時，最壞約剩 "
                    f"NT${worst[1]:,.0f}。市場下跌時請避免恐慌性贖回。"), []
        return "壓力測試結果見上表；市場下跌時請避免恐慌性贖回。", []
    if sid == "s7_suitability":
        answers = d.get("answers") or {}
        warns = d.get("warns") or []
        lines = [f"{w}：{answers.get(w) or warn_note(w)}" for w in warns]
        return ("適合度說明：建議方案的商品等級都在客戶可承受範圍內。\n" + "\n".join(lines)).strip(), list(warns)
    if sid == "s9_followup":
        return "建議每半年檢視一次配置與目標進度；KYC 到期前提醒客戶重新評估；配置偏離目標時再平衡。", []
    return "", []


DRAFT_ORDER = ("s1_profile", "s2_health", "s3_goal", "s4_plans", "s5_products", "s6_stress", "s9_followup")
PLAN_SECTIONS = ("s4_plans", "s5_products", "s6_stress")


def client_summary(name: str, risk: str, plan: dict, worst_value: float | None) -> str:
    items = [i for i in plan.get("items", []) if i.get("weight")]
    lines = [f"{name}您好：", f"這份建議是依照您「{risk}型」的風險屬性準備的。",
             "建議的分配：" + "、".join(f"{i.get('name', i['product_id'])} {i['weight'] * 100:.0f}%" for i in items) + "。"]
    if worst_value:
        lines.append(f"風險提醒：在模擬的市場大跌情境中，投入 100 萬元時，最壞約剩 NT${worst_value:,.0f}。"
                     "市場下跌時，請先與理專討論，避免急著賣出。")
    lines.append("投資有風險，過去績效不代表未來表現；有配息的商品，配息可能來自本金。")
    lines.append("本摘要由 AI 輔助產生，經理財專員審閱。")
    return "\n".join(lines)


def talking_points(risk: str, plan_id: str, warns: list[str]) -> str:
    lines = ["面談重點（理專用）：",
             f"1. 確認客戶狀況未改變：風險屬性仍為{risk}型，資金用途與期限不變。",
             f"2. 說明建議方案 {plan_id} 與現有部位的差異及調整原因。"]
    lines += [f"3. {w}：依第七段說明向客戶解釋，並取得客戶確認或記錄意願。" for w in warns]
    lines.append("4. 說明費用與第八段的風險揭露；客戶問到報酬時，說明為模擬資料、非保證。")
    return "\n".join(lines)
