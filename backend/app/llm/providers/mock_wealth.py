"""流程 B 的離線 mock 劇本（F-27，README 11.7）：mock provider 看到工具清單有 check_compliance 時改用這裡。

判斷順序：
  1. 問題含「送出」：submit_for_review（會跳確認卡）→ 回報結果。
  2. 問題含「建議書／規劃／面談／健檢／準備／部位」：依客戶跑劇本。
     - 先 get_client_profile；KYC 過期（陳怡君）→ 停止，提醒重做 KYC、不能引導作答。
     - 目標是教育金（林美華）：plan_goal → search_products（RR 上限內）→ search_bank_docs → 回覆兩個選項，不提高風險。
     - 其他（王建民與其他客戶）：get_holdings → analyze_portfolio → plan_goal → search_bank_docs×2 → search_products
       → build_allocation（王建民的第一版**故意保留 20% RR5 基金**）→ run_stress_test → write_section×7
       → check_compliance →（有 BLOCK）build_allocation 第二版 → run_stress_test → write_section 更新
       → write_section 第 7 段說明 WARN → check_compliance → 回覆理專。
  3. 其他問題含規定類關鍵字：search_bank_docs 後摘錄回覆（同流程 R 的知識問答）。
文字段落是固定模板，但數字一律從工具結果取，所以會通過數字追溯（R-W14）。
"""
from __future__ import annotations

import re
from typing import Any

from ..types import LLMResponse, ToolCall
from .mock_provider import KB_FOOTER, KB_KEYWORDS, NOT_FOUND_REPLY, _current_turn, _kb_reply, _load, _sub_questions

MC_WORDS = ("蒙地卡羅", "成功機率", "機率")
DOMESTIC_WORDS = ("不想碰海外", "不碰海外", "不要海外", "只要台灣", "只投資台灣", "不想要海外")
SUMMARY_WORDS = ("客戶版", "白話", "面談重點", "給客戶看")
# 客戶不想碰海外：只用投資台灣、新臺幣計價的商品（依 RR 上限挑）
DOMESTIC_PLANS = {
    4: {"WP-018": 0.2, "WP-017": 0.1, "WP-006": 0.3, "WP-023": 0.1, "WP-001": 0.3},
    2: {"WP-006": 0.3, "WP-023": 0.2, "WP-001": 0.3, "deposit": 0.2},
}
PROPOSAL_WORDS = ("建議書", "規劃", "面談", "健檢", "準備", "部位")
KB_WORDS = ("RR", "看法", "研究部", "高齡", "KYC", "配息", "贖回", "警語", "揭露", "規定", "費用", "手續費", "適合度", "PRR", "禁用",
            "保本", "借款", "風險", "商品", "WP-", "閉鎖", "定存", "理專") + KB_KEYWORDS

# 王建民（W001）的兩版方案：第一版故意保留 20% 的 RR5 單一國家基金（WP-019）→ R-W02、R-W06 BLOCK
WANG_PLAN_1 = {"WP-019": 0.2, "WP-004": 0.25, "WP-013": 0.2, "WP-010": 0.2, "WP-001": 0.15}
WANG_PLAN_2 = {"WP-013": 0.25, "WP-004": 0.25, "WP-010": 0.2, "WP-023": 0.1, "WP-006": 0.1, "WP-001": 0.1}
GENERIC_PLANS = {
    "保守": {"WP-006": 0.3, "WP-003": 0.25, "WP-005": 0.25, "WP-001": 0.2},
    "穩健": {"WP-013": 0.25, "WP-004": 0.25, "WP-010": 0.2, "WP-006": 0.2, "WP-001": 0.1},
    "積極": {"WP-014": 0.3, "WP-015": 0.2, "WP-013": 0.2, "WP-004": 0.2, "WP-001": 0.1},
}
RISK_LIMIT = {"保守": 2, "穩健": 4, "積極": 5}
WRITE_ORDER = ("s1_profile", "s2_health", "s3_goal", "s4_plans", "s5_products", "s6_stress", "s9_followup")
REVISED = ("s4_plans", "s5_products", "s6_stress")

THOUGHTS = {
    "get_client_profile": "計畫：讀客戶 → 讀部位與健檢 → 目標試算 → 查規定 → 挑商品 → 配方案 → 壓力測試 → 寫初稿 → 合規檢查。先讀客戶檔案與 KYC。",
    "get_holdings": "KYC 有效。接著讀持有部位。",
    "analyze_portfolio": "做現況健檢：配置、PRR、集中度、歷史表現、費用、流動性。",
    "plan_goal": "用客戶的目標做試算（假設報酬標在結果裡）。",
    "search_bank_docs": "查示範銀行的內規，回答要標出處。",
    "search_products": "依客戶等級上限與投資期限篩選商品。",
    "build_allocation": "配一個方案，讓程式算 PRR、歷史指標、費用與流動性。",
    "run_stress_test": "對方案做壓力測試。",
    "write_section": "把這一段寫進建議書（數字只用工具結果）。",
    "check_compliance": "初稿完成，跑合規檢查（純程式規則）。",
    "submit_for_review": "理專要送出：送主管覆核前會跳確認卡。",
}


def _dig(obj: Any, *paths: str, default: Any = None) -> Any:
    """依序試幾個路徑（a.b.c），回第一個找得到的值。引擎回傳的鍵名以這裡的候選為準。"""
    for path in paths:
        cur = obj
        for key in path.split("."):
            if isinstance(cur, dict) and key in cur:
                cur = cur[key]
            else:
                cur = None
                break
        if cur is not None:
            return cur
    return default


def _pct(x: float) -> str:
    return f"{x * 100:.1f}%"


def _wan(n: float) -> str:
    return f"約 {n / 10000:,.0f} 萬元"


class WealthScript:
    def __init__(self, system: str, messages, tools):
        self.question, self.calls, self.results = _current_turn(messages)
        self.tools = {t.name for t in tools}
        m = re.search(r"客戶編號 (W\d{3})", system)
        self.customer_id = m.group(1) if m else ""
        self.n = len(messages)

    # ---- 讀這一輪的工具結果 ----
    def done(self, name: str) -> list[tuple[dict, dict]]:
        return [(c, _load(self.results[c["id"]])) for c in self.calls if c["name"] == name and c["id"] in self.results]

    def last(self, name: str) -> dict:
        d = self.done(name)
        return d[-1][1] if d else {}

    def last_call_failed(self) -> bool:
        if not self.calls:
            return False
        r = self.results.get(self.calls[-1]["id"])
        return bool(r and r.get("is_error"))

    # ---- 回應 ----
    def call(self, name: str, args: dict, thought: str | None = None) -> LLMResponse:
        call_id = f"mock_{self.n}_{name}_{len(self.calls)}"
        text = thought if thought is not None else THOUGHTS.get(name, "")
        content = ([{"type": "text", "text": text}] if text else []) + [
            {"type": "tool_use", "id": call_id, "name": name, "input": args}]
        return LLMResponse(content=content, text=text, tool_calls=[ToolCall(call_id, name, args)],
                           stop_reason="tool_use", provider="mock", model="mock-script-v1")

    @staticmethod
    def reply(text: str) -> LLMResponse:
        return LLMResponse(content=[{"type": "text", "text": text}], text=text, stop_reason="end_turn",
                           provider="mock", model="mock-script-v1")

    # ---- 主流程 ----
    def next(self) -> LLMResponse:
        q = self.question
        if self.last_call_failed() and not self.calls[-1]["name"] == "write_section":
            err = _load(self.results[self.calls[-1]["id"]]).get("error", "未知錯誤")
            return self.reply(f"這一步沒有成功：{err}。請理專確認後再試一次。")
        upload = re.search(r"up_[0-9a-f]{16}", q)
        if upload and any(w in q for w in ("錄音", "面談", "逐字稿", "音檔")):
            return self.meeting(upload.group(0))
        if upload and any(w in q for w in ("判讀", "對帳單", "文件", "存摺")):
            return self.document(upload.group(0))
        if "送出" in q:
            return self.submit()
        if any(w in q for w in MC_WORDS):
            return self.monte_carlo()
        if any(w in q for w in DOMESTIC_WORDS):
            return self.domestic()
        if any(w in q for w in SUMMARY_WORDS):
            return self.client_summary()
        if any(w in q for w in PROPOSAL_WORDS):
            return self.proposal()
        if any(w in q for w in KB_WORDS):
            return self.knowledge()
        return self.reply("（離線示範模式）我可以幫理專：準備投資建議書（健檢、目標試算、配置、壓力測試、合規檢查）、"
                          "查示範銀行的財管內規與商品說明。試試看：「幫我準備這位客戶下週面談的建議書」。")

    def knowledge(self) -> LLMResponse:
        asked = [c["input"].get("query") for c in self.calls if c["name"] == "search_bank_docs"]
        todo = [s for s in _sub_questions(self.question) if s not in asked]
        if todo:
            return self.call("search_bank_docs", {"query": todo[0]})
        parts = []
        searches = [c for c in self.calls if c["name"] == "search_bank_docs"]
        for c in searches:
            parts.append(_kb_reply(self.results[c["id"]], c["input"].get("query", "") if len(searches) > 1 else ""))
        if any("[KB-" in p for p in parts):
            parts.append(KB_FOOTER)
        return self.reply("\n\n".join(parts) or NOT_FOUND_REPLY)

    def submit(self) -> LLMResponse:
        done = self.done("submit_for_review")
        if not done and not any(c["name"] == "submit_for_review" for c in self.calls):
            return self.call("submit_for_review", {"note": "已依合規檢查結果修正，WARN 均已說明。"})
        call = next(c for c in self.calls if c["name"] == "submit_for_review")
        block = self.results.get(call["id"], {})
        data = _load(block) if block else {}
        if block.get("is_error"):
            return self.reply(f"還不能送出：{data.get('error', '')}")
        if data.get("status") == "cancelled_by_user":
            return self.reply("好的，先不送出。建議書維持草稿，您可以繼續在「建議書」分頁修改。")
        return self.reply(f"已送出主管覆核：{data.get('proposal_id', '')} 狀態改為「待主管覆核」，建議書已鎖定。")

    def proposal(self) -> LLMResponse:
        profile = self.last("get_client_profile")
        if not profile:
            return self.call("get_client_profile", {})
        if profile.get("kyc_expired"):
            return self.reply(
                f"{profile['name']} 的 KYC 已在 {profile['kyc']['expires_on']} 過期，依規定**不能產出建議書**。\n\n"
                "請先安排客戶重新填寫 KYC 風險屬性問卷；問卷要由客戶依自己的狀況作答，"
                "我們不能引導或暗示客戶怎麼填來符合某個商品的等級。重做完成後再幫您準備建議書。")
        goals = profile.get("goals") or []
        goal = goals[0] if goals else {"type": "growth", "years": profile["kyc"].get("horizon_years", 5)}
        if goal.get("type") == "education":
            return self.education(profile, goal)
        return self.full(profile, goal)

    # ---- 林美華：教育金目標，保守型 ----
    def education(self, profile: dict, goal: dict) -> LLMResponse:
        limit = RISK_LIMIT.get(profile["kyc"]["risk_profile"], 2)
        if not self.done("plan_goal"):
            return self.call("plan_goal", {"goal_type": "education", "target_amount": goal.get("target_amount", 0),
                                           "years": goal.get("years", 12), "current_amount": goal.get("current_amount", 0),
                                           "monthly_contribution": goal.get("monthly_contribution", 0),
                                           "assumed_return": 0.02})
        if not self.done("search_products"):
            return self.call("search_products", {"max_rr": limit})
        if not self.done("search_bank_docs"):
            return self.call("search_bank_docs", {"query": f"{profile['kyc']['risk_profile']}型客戶 可推介的商品風險等級 RR 對照"})
        plan = self.last("plan_goal")
        cite = self.first_citation()
        gap = _dig(plan, "gap", "shortfall")
        need_monthly = _dig(plan, "required_monthly_contribution", "required_monthly")
        need_return = _dig(plan, "required_annual_return", "required_return")
        lines = [f"{profile['name']} 是{profile['kyc']['risk_profile']}型，只能使用 RR{limit} 以內的商品{f' [{cite}]' if cite else ''}。"]
        if gap is not None:
            lines.append(f"- 以假設年報酬 {_pct(_dig(plan, 'assumptions.assumed_annual_return', 'inputs.assumed_return', default=0.02))} 試算，"
                         f"距離目標還差 NT${gap:,.0f}。")
        if need_return is not None:
            lines.append(f"- 要達成目標需要年報酬 {_pct(need_return)}，超過保守型商品合理的預期報酬。")
        lines.append("\n不能用提高風險的方式補缺口。建議和客戶討論這兩個選項：")
        if need_monthly is not None:
            lines.append(f"1. 提高每月投入到 NT${need_monthly:,.0f}；")
        else:
            lines.append("1. 提高每月投入；")
        lines.append("2. 延長期限或降低目標金額。\n\n確定方向後，我再用 RR 等級內的商品幫您配置。")
        return self.reply("\n".join(lines))

    # ---- 王建民與其他客戶：完整建議書 ----
    def full(self, profile: dict, goal: dict) -> LLMResponse:
        risk = profile["kyc"]["risk_profile"]
        limit = RISK_LIMIT.get(risk, 4)
        horizon = profile["kyc"].get("horizon_years") or goal.get("years") or 10
        if not self.done("get_holdings"):
            return self.call("get_holdings", {})
        if not self.done("analyze_portfolio"):
            return self.call("analyze_portfolio", {})
        if not self.done("plan_goal"):
            args = {"goal_type": goal.get("type", "growth"), "years": goal.get("years") or horizon,
                    "current_amount": goal.get("current_amount") or profile.get("investable_assets", 0),
                    "assumed_return": 0.04}
            for k in ("target_amount", "monthly_contribution", "monthly_withdrawal"):
                if goal.get(k):
                    args[k] = goal[k]
            return self.call("plan_goal", args)
        searches = self.done("search_bank_docs")
        queries = ["商品適合度 風險屬性與 RR 對照 PRR", "高齡客戶 推介 RR5 商品 閉鎖期 定存到期"]
        if len(searches) < len(queries):
            return self.call("search_bank_docs", {"query": queries[len(searches)]})
        if not self.done("search_products"):
            return self.call("search_products", {"max_rr": limit, "max_maturity_months": int(horizon) * 12})

        wang = self.customer_id == "W001"
        plans = self.done("build_allocation")
        checks = self.done("check_compliance")
        funding = ["time_deposit_matured"] if any(h.get("deposit_type") == "time" for h in self.last("get_holdings").get("holdings", [])) else []
        if not plans:
            weights = WANG_PLAN_1 if wang else GENERIC_PLANS.get(risk, GENERIC_PLANS["穩健"])
            return self.call("build_allocation", {"name": "方案一：保留部分原有基金" if wang else "建議方案",
                                                  "weights": weights, "funding_sources": funding})
        if len(self.done("run_stress_test")) < len(plans):
            return self.call("run_stress_test", {"plan_id": plans[-1][1].get("plan_id")})

        written = [c["input"]["section_id"] for c, r in self.done("write_section") if r.get("status") != "rejected"]
        tried = [c["input"]["section_id"] for c, _ in self.done("write_section")]
        if not checks:
            for sid in WRITE_ORDER:
                if sid not in written:
                    return self.write(sid, profile, retry=tried.count(sid) > 0)
            return self.call("check_compliance", {})

        last_check = checks[-1][1]
        if last_check.get("block_count") and len(plans) < 2 and last_check.get("revision_round", 1) < 3:
            weights = WANG_PLAN_2 if wang else dict(GENERIC_PLANS["保守"])
            blocks = "、".join(last_check.get("blocks", []))
            return self.call("build_allocation", {"name": "方案二：換成等級內的全球股票", "weights": weights,
                                                  "funding_sources": funding},
                             thought=f"合規檢查擋下（{blocks}）：RR5 的單一國家基金不能再推介給這位客戶。"
                                     "把它換成 RR4 的全球股票基金，重新配置"
                                     + ("；Guardrails 攔下的過度承諾說法，改寫第四段時拿掉。"
                                        if any(b.startswith("GR") for b in last_check.get("blocks", [])) else "。"))
        # 以最後一次 build_allocation 的位置為界，看之後做了什麼
        pos = {c["id"]: k for k, c in enumerate(self.calls)}
        plan_pos = pos[plans[-1][0]["id"]]
        writes_after = [(pos[c["id"]], c["input"]["section_id"], r) for c, r in self.done("write_section")
                        if pos[c["id"]] > plan_pos]
        checks_after = [(pos[c["id"]], r) for c, r in checks if pos[c["id"]] > plan_pos]
        if len(plans) >= 2:
            for sid in REVISED:
                ok = [w for w in writes_after if w[1] == sid and w[2].get("status") != "rejected"]
                if not ok:
                    return self.write(sid, profile, retry=any(w[1] == sid for w in writes_after))
            if not checks_after:
                return self.call("check_compliance", {}, thought="方案改好了，再跑一次合規檢查。")
        last_pos, last_check = (checks_after or [(pos[checks[-1][0]["id"]], checks[-1][1])])[-1]
        s7_after = [w for w in writes_after if w[1] == "s7_suitability" and w[0] > last_pos]
        if last_check.get("block_count"):
            return self.final(profile)
        if last_check.get("unaddressed_warns") and not s7_after:
            return self.write("s7_suitability", profile, retry=False)
        if s7_after:
            return self.call("check_compliance", {}, thought="WARN 都寫了說明，再跑一次合規檢查。")
        return self.final(profile)

    # ---- F-32／F-33：面談錄音 → 逐字稿 → 重點與 KYC 落差 ----
    def meeting(self, file_id: str) -> LLMResponse:
        if not self.done("transcribe_meeting"):
            return self.call("transcribe_meeting", {"file_id": file_id}, thought="先把面談錄音轉成逐字稿（Transcribe）。")
        if not self.done("summarize_meeting"):
            return self.call("summarize_meeting", {"file_id": file_id, "customer_id": self.customer_id},
                             thought="整理面談重點，並跟客戶的 KYC 比對有沒有落差。")
        sm = self.last("summarize_meeting")
        lines = ["面談錄音整理好了（逐字稿由 Transcribe 轉出，重點已附逐字稿時間）。重點："]
        for pt in sm.get("points", [])[:6]:
            lines.append(f"- {pt.get('category', '')}：{pt.get('text', '')} {pt.get('time', '')}")
        for gap in sm.get("kyc_gaps", []):
            lines.append(f"\n⚠ KYC 落差：{gap.get('message', '')}")
        if sm.get("kyc_gaps"):
            lines.append("我不會依口述改客戶的風險屬性；建議書仍以現有 KYC 為準。請安排客戶重做 KYC 問卷（不能引導作答）。")
        lines.append("\n完整逐字稿與面談紀錄在右側「面談紀錄」分頁，可以點時間跳到那一段。")
        return self.reply("\n".join(lines))

    # ---- F-31：文件判讀 ----
    def document(self, file_id: str) -> LLMResponse:
        if not self.done("extract_document"):
            return self.call("extract_document", {"file_id": file_id},
                             thought="先判讀這份文件，抽出持有部位；核對卡上請理專確認，確認後才寫入。")
        r = self.last("extract_document")
        if r.get("status") == "cancelled_by_user":
            return self.reply("好的，這份文件的判讀結果沒有寫入。需要的話可以重新上傳，或直接告訴我持有部位。")
        lines = [f"已寫入 {r.get('institution') or '他行'}（{r.get('date') or '日期不明'}）的 {len(r.get('holdings', []))} 筆持有部位"
                 + ("，以理專修改後的值為準" if r.get("edited") else "") + "："]
        for h in r.get("holdings", []):
            mv = h.get("market_value")
            lines.append(f"- {h.get('name')}：" + (f"{h.get('currency') or 'TWD'} {mv:,.0f}" if mv is not None else "市值未填"))
        lines.append(f"\n台幣部位合計 NT${r.get('total_market_value_twd', 0):,}。這些是他行資產，只做整體配置參考；"
                     "要重新產生建議書時我會一起考慮。")
        return self.reply("\n".join(lines))

    # ---- F-29：蒙地卡羅 ----
    def monte_carlo(self) -> LLMResponse:
        prop = self.last("get_proposal")
        if not prop:
            return self.call("get_proposal", {}, thought="先讀目前建議書的建議方案與目標。")
        profile = self.last("get_client_profile")
        if not profile:
            return self.call("get_client_profile", {})
        goals = profile.get("goals") or []
        goal = goals[0] if goals else {"type": "growth", "years": profile["kyc"].get("horizon_years", 10)}
        if not self.done("plan_goal"):
            args = {"goal_type": goal.get("type", "growth"), "years": goal.get("years") or 10,
                    "current_amount": goal.get("current_amount") or profile.get("investable_assets", 0),
                    "assumed_return": 0.04, "method": "monte_carlo"}
            for k in ("target_amount", "monthly_contribution", "monthly_withdrawal"):
                if goal.get(k):
                    args[k] = goal[k]
            return self.call("plan_goal", args, thought="用建議方案的歷史月報酬重抽樣 1,000 次，看達成目標的機率。")
        mc = self.last("plan_goal").get("monte_carlo") or {}
        prob = mc.get("success_probability")
        lines = [f"以建議方案 {mc.get('plan_id', '')} 的模擬歷史月報酬重抽樣 {mc.get('runs', 1000):,} 次（固定種子，可重現）："]
        if prob is not None:
            lines.append(f"- 達成機率約 {_pct(prob)}（條件：{mc.get('success_criterion', '')}）。")
        lines.append(f"- 期末金額：較差情境（第 10 百分位）NT${mc.get('end_value_p10', 0):,}、中間（第 50 百分位）"
                     f"NT${mc.get('end_value_p50', 0):,}、較好（第 90 百分位）NT${mc.get('end_value_p90', 0):,}。")
        lines.append("這是用模擬資料算出的情境分布，不是保證；已更新到建議書第 3 段的計算結果。")
        return self.reply("\n".join(lines))

    # ---- F-29：對話式修改方案（客戶不想碰海外） ----
    def domestic(self) -> LLMResponse:
        prop = self.last("get_proposal")
        if not prop:
            return self.call("get_proposal", {}, thought="先讀目前的建議方案。")
        profile = self.last("get_client_profile")
        if not profile:
            return self.call("get_client_profile", {})
        if profile.get("kyc_expired"):
            return self.proposal()
        risk = profile["kyc"]["risk_profile"]
        limit = RISK_LIMIT.get(risk, 4)
        plans = self.done("build_allocation")
        if not plans:
            weights = DOMESTIC_PLANS[4 if limit >= 4 else 2]
            return self.call("build_allocation", {"name": "只投資台灣的方案", "weights": weights},
                             thought=f"客戶不想碰海外：改用投資台灣、新臺幣計價的商品，並維持在{risk}型的 RR{limit} 以內，重新配置。")
        if len(self.done("run_stress_test")) < len(plans):
            return self.call("run_stress_test", {"plan_id": plans[-1][1].get("plan_id")})
        written = [c["input"]["section_id"] for c, r in self.done("write_section") if r.get("status") != "rejected"]
        tried = [c["input"]["section_id"] for c, _ in self.done("write_section")]
        for sid in REVISED:
            if sid not in written:
                return self.write(sid, profile, retry=sid in tried)
        checks = self.done("check_compliance")
        if not checks:
            return self.call("check_compliance", {}, thought="方案改好了，重新做合規檢查。")
        last = checks[-1][1]
        pos = {c["id"]: k for k, c in enumerate(self.calls)}
        s7_after = [c for c, r in self.done("write_section") if c["input"]["section_id"] == "s7_suitability"
                    and r.get("status") != "rejected" and pos[c["id"]] > pos[checks[-1][0]["id"]]]
        if not last.get("block_count") and last.get("unaddressed_warns") and len(checks) < 3:
            if not s7_after:
                return self.write("s7_suitability", profile, retry=False)
        if s7_after:
            return self.call("check_compliance", {}, thought="WARN 都寫了說明，再跑一次合規檢查。")
        plan = plans[-1][1]
        prr = _dig(plan, "prr.prr", "prr")
        ids = "、".join(i["product_id"] for i in plan.get("items", []) if i["product_id"] != "deposit")
        lines = [f"已依客戶「不想碰海外」改成{plan.get('name', '新方案')}（{plan.get('plan_id', '')}）：{ids}，組合風險等級 PRR {prr}。"]
        if last.get("block_count"):
            lines.append(f"- 合規檢查仍有 BLOCK：{'、'.join(last.get('blocks', []))}，請理專決定怎麼處理。")
        else:
            lines.append(f"- 合規檢查沒有 BLOCK；WARN：{'、'.join(last.get('warns', [])) or '無'}（已在第七段說明）。")
            lines.append("- 注意：只投資台灣，市場集中度比原方案高，第六段的壓力測試已更新。請在「建議書」分頁審閱。")
        return self.reply("\n".join(lines))

    # ---- F-29：客戶版摘要與面談重點 ----
    def client_summary(self) -> LLMResponse:
        prop = self.last("get_proposal")
        if not prop:
            return self.call("get_proposal", {}, thought="先讀目前的建議書，再寫客戶版摘要與面談重點。")
        written = [c["input"]["section_id"] for c, r in self.done("write_section") if r.get("status") != "rejected"]
        tried = [c["input"]["section_id"] for c, _ in self.done("write_section")]
        for sid in ("client_summary", "talking_points"):
            if sid not in written:
                text = self.summary_text(sid, prop)
                if sid in tried:
                    text = re.sub(r"[0-9０-９][0-9,，.．%％]*", "", text)
                return self.call("write_section", {"section_id": sid, "text": text})
        return self.reply(f"已寫好{prop.get('client_name', '')}的客戶版白話摘要與理專面談重點（建議書最後兩段）。"
                          "可以在「建議書」分頁按「列印客戶版」印給客戶。")

    def summary_text(self, sid: str, prop: dict) -> str:
        plan = prop.get("recommended_plan") or {}
        items = [i for i in plan.get("items", []) if i.get("weight")]
        worst = prop.get("stress_worst") or {}
        name = prop.get("client_name", "")
        if sid == "client_summary":
            lines = [f"{name}您好：", f"這份建議是依照您「{prop.get('risk_profile', '')}型」的風險屬性準備的。"]
            lines.append("建議的分配：" + "、".join(f"{i['name']} {i['weight'] * 100:.0f}%" for i in items) + "。")
            if worst.get("worst_value"):
                lines.append(f"風險提醒：在模擬的市場大跌情境中，投入 100 萬元時，最壞約剩 NT${worst['worst_value']:,.0f}。"
                             "市場下跌時，請先和理專討論，不要急著賣出。")
            lines.append("投資有風險，過去績效不代表未來表現；有配息的商品，配息可能來自本金。")
            lines.append("本摘要由 AI 輔助產生，經理財專員審閱。")
            return "\n".join(lines)
        check = prop.get("latest_check") or {}
        lines = ["面談重點（理專用）：",
                 f"1. 先確認客戶的狀況沒有改變：風險屬性仍是{prop.get('risk_profile', '')}型、資金用途與期限不變。",
                 f"2. 說明建議方案 {plan.get('plan_id', '')} 與現有部位的差別，以及調整的原因。"]
        for w in check.get("warns", []):
            lines.append(f"3. {w}：照第七段的說明向客戶解釋，並取得客戶確認或記錄意願。")
        lines.append("4. 說明費用與第八段的風險揭露；客戶問到報酬時，強調是模擬資料、不是保證。")
        return "\n".join(lines)

    def first_citation(self, prefer: str = "") -> str:
        for _, r in self.done("search_bank_docs"):
            for p in r.get("passages", []):
                if not prefer or p["id"].startswith(prefer):
                    return p["id"]
        return ""

    def write(self, sid: str, profile: dict, retry: bool) -> LLMResponse:
        text, addresses = self.section_text(sid, profile)
        if retry:  # 上一次被退回：改成不含數字的保守寫法
            text = re.sub(r"[0-9０-９][0-9,，.．%％]*", "", text)
        args = {"section_id": sid, "text": text}
        if addresses:
            args["addresses"] = addresses
        return self.call("write_section", args)

    def section_text(self, sid: str, profile: dict) -> tuple[str, list[str]]:
        name, risk = profile["name"], profile["kyc"]["risk_profile"]
        analysis = self.last("analyze_portfolio")
        goal = self.last("plan_goal")
        plans = self.done("build_allocation")
        plan = plans[-1][1] if plans else {}
        stress = self.last("run_stress_test")
        cite = self.first_citation("KB-POL-02")
        cite_old = self.first_citation("KB-POL-03")
        if sid == "s1_profile":
            elderly = "，屬高齡客戶" if profile.get("is_elderly") else ""
            return (f"{name}今年 {profile['age']} 歲{elderly}，KYC 風險屬性為{risk}型，投資期限 "
                    f"{profile['kyc'].get('horizon_years')} 年，可投資資產{_wan(profile['investable_assets'])}。"
                    f"投資目的：{profile['kyc'].get('objective', '')}。"), []
        if sid == "s2_health":
            prr = _dig(analysis, "prr.prr", "prr")
            over = _dig(analysis, "over_limit", "over_limit_products", default=[]) or []
            over_txt = "、".join(_dig(o, "product_id", default=str(o)) if isinstance(o, dict) else str(o) for o in over)
            text = f"現有部位的組合風險等級 PRR 為 {prr}。"
            if over_txt:
                text += f"其中 {over_txt} 的風險等級超過{risk}型可承受的上限{f' [{cite}]' if cite else ''}，建議調整。"
            mdd = _dig(analysis, "performance.max_drawdown", "max_drawdown")
            if isinstance(mdd, (int, float)):
                text += f"以模擬歷史資料計算，現有組合最大回撤為 {_pct(mdd)}。"
            return text, []
        if sid == "s3_goal":
            years = _dig(goal, "years_lasting", "lasting_years", "years_sustainable")
            w = _dig(goal, "assumptions.monthly_withdrawal", "monthly_withdrawal")
            r = _dig(goal, "assumptions.assumed_annual_return", "inputs.assumed_return")
            if years is not None and w:
                return (f"以假設年報酬 {_pct(r or 0)} 試算，每月提領 NT${w:,.0f}，資金約可支應 {years:.1f} 年。"
                        "實際結果會隨市場變動，假設報酬不代表未來績效。"), []
            return "目標試算結果見上表；假設報酬不代表未來績效。", []
        if sid == "s4_plans":
            prr = _dig(plan, "prr.prr", "prr")
            ar = _dig(plan, "performance.annual_return", "metrics.annual_return", "annual_return")
            mdd = _dig(plan, "performance.max_drawdown", "metrics.max_drawdown", "max_drawdown")
            text = f"建議採用{plan.get('name', '此方案')}（{plan.get('plan_id', '')}），組合風險等級 PRR 為 {prr}"
            if isinstance(ar, (int, float)) and isinstance(mdd, (int, float)):
                text += f"；以模擬歷史資料計算，年化報酬 {_pct(ar)}、最大回撤 {_pct(mdd)}"
            text += "。"
            if self.customer_id == "W001" and str(plan.get("name", "")).startswith("方案一"):
                # demo 劇本（README 12.8 第 3 步）：第一版初稿有一句過度承諾，段落檢查的禁用語清單沒有，
                # 要靠第二層 Guardrails（拒絕主題：保證獲利）攔下；第二版改寫時拿掉
                text += "原有的基金只要長期持有，一定會回本。"
            return text, []
        if sid == "s5_products":
            ids = "、".join(i["product_id"] for i in plan.get("items", []))
            return (f"建議商品為 {ids}，均在{risk}型可承受的等級內{f' [{cite}]' if cite else ''}；"
                    "各商品的費用、配息與流動性列於下表與第八段的揭露。"), []
        if sid == "s6_stress":
            worst = None
            for sc in _dig(stress, "scenarios", "results", default=[]) or []:
                v = _dig(sc, "worst_value", "min_value", "trough_value")
                if isinstance(v, (int, float)) and (worst is None or v < worst[1]):
                    worst = (sc.get("name", ""), v)
            if worst:
                return (f"在模擬的壓力情境中，最不利的是「{worst[0]}」：投入 100 萬元時，最壞約剩 "
                        f"NT${worst[1]:,.0f}。市場下跌時請避免恐慌性贖回。"), []
            return "壓力測試結果見上表；市場下跌時請避免恐慌性贖回。", []
        if sid == "s9_followup":
            return "建議每半年檢視一次配置與目標進度；KYC 到期前提醒客戶重新評估；配置偏離目標時再平衡。", []
        if sid == "s7_suitability":
            checks = self.done("check_compliance")
            warns = checks[-1][1].get("warns", []) if checks else []
            notes = {
                "R-W05": "單一商品或資產類別比重偏高，已向客戶說明集中風險。",
                "R-W07": f"建議中的保本結構型商品有閉鎖期且提前贖回有損失，已用白話向客戶說明流動性，並取得客戶確認{f' [{cite_old}]' if cite_old else ''}。",
                "R-W09": "資金來自定存到期，客戶表示願意轉作投資，已記錄客戶意願。",
                "R-W11": "建議後存款低於緊急預備金建議水準，已提醒客戶保留生活費。",
                "R-W15": "賣出持有未滿一年的商品，理由是原商品超出客戶目前的風險等級。",
            }
            lines = [f"{w}：{notes.get(w, '已向客戶說明並記錄。')}" for w in warns]
            return ("適合度說明：建議方案的商品等級都在客戶可承受範圍內。\n" + "\n".join(lines)), list(warns)
        return "", []

    def final(self, profile: dict) -> LLMResponse:
        checks = self.done("check_compliance")
        first, last = checks[0][1], checks[-1][1]
        lines = [f"{profile['name']} 的建議書草稿完成。"]
        if first.get("block_count"):
            lines.append(f"- 第一版方案被合規檢查擋下（{'、'.join(first.get('blocks', []))}），已改成第二版方案。")
        if last.get("block_count"):
            lines.append(f"- 目前仍有 BLOCK：{'、'.join(last.get('blocks', []))}，請理專決定怎麼處理。")
        else:
            warns = last.get("warns", [])
            lines.append(f"- 最新一次檢查沒有 BLOCK；有 {len(warns)} 個 WARN（{'、'.join(warns)}），已在第七段附說明。")
            lines.append("請在「建議書」分頁審閱，需要時可以直接改文字；確認後跟我說「送出覆核」。")
        return self.reply("\n".join(lines))


def complete(system: str, messages, tools) -> LLMResponse:
    return WealthScript(system, messages, tools).next()
