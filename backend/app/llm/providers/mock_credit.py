"""流程 A 的離線 mock 劇本（F-68，README 13.7）：mock provider 看到工具清單有 check_credit_compliance 時改用這裡。

判斷順序：
  1. 「送審」：submit_credit_case（會跳確認卡）→ 回報。
  2. 「回覆」「已回覆」「更新報告」：RM 回覆審查員之後 → 依回覆更新第 6 段、加承諾條件（propose_terms）→ 改第 12 段
     → 合規檢查 → submit_credit_case（確認卡）。RM 的回覆從系統提示詞讀（撰寫 Agent 看得到 RM 的回覆，但不能替 RM 回答）。
  3. 「定存質押」「同意…擔保」：RM 同意改成擔保（CR-002）→ update_credit_case → 重算 → 改段落 → 檢查 → 說明 WARN → AI 審查員。
  4. 「授信報告／報告／做這件／徵信」：完整劇本。
     讀案件 → 借戶 → 文件齊備（缺件就查 KB-CR-03 後停，CR-003）→ 外部與聯徵 → 財務 → 往來 → 交叉驗證 → 額度試算
     → 擔保信保 → 5P → 查規定 → 條件建議（第一版用申請金額）→ 寫段落 → 合規檢查
     → R-C04（利害關係人＋無擔保）：停下來提出兩個選項，不自己改條件（CR-002）
     → R-C08（超過上限 150%）：改成上限的 1.1 倍（取整到 10 萬）→ 重寫第 1、7、12 段 → 再檢查（CR-001）
     → WARN 寫進第 13 段 → 再檢查 → request_ai_review → 回覆 RM 請回覆 high 問題。
  5. 規定類問題：search_bank_docs 摘錄（同流程 B）。
段落文字是模板，數字一律從工具結果取，所以會通過數字追溯（R-C13）。
"""
from __future__ import annotations

import math
import re
from typing import Any

from ..types import LLMResponse, ToolCall
from .mock_provider import _current_turn, _load

SUBMIT_WORDS = ("送審", "送出")
ANSWERED_WORDS = ("已回覆", "回覆完", "回覆了", "更新報告")
SECURED_WORDS = ("定存質押", "提供擔保", "改成擔保", "十足擔保", "同意擔保")
REPORT_WORDS = ("授信報告", "報告", "做這件", "徵信", "這個案件", "這件")
FIRST_WRITE = ("c1_summary", "c2_borrower", "c3_business", "c4_financials", "c5_relationship", "c6_findings",
               "c7_need", "c8_repayment", "c10_score", "c11_risks", "c12_terms")
ANALYSIS = ("get_borrower_profile", "check_documents", "get_external_checks", "analyze_financials",
            "analyze_bank_relationship", "cross_validate", "estimate_credit_need", "evaluate_collateral", "score_credit")
BASIS = {"working_capital": "營運週期法", "vat_401": "401 銷項推估", "financials": "財報營收"}

THOUGHTS = {
    "get_credit_case": "計畫：讀案件 → 文件齊備 → 外部與聯徵 → 財務分析 → 往來實績 → 三流交叉驗證 → 額度試算 → 擔保與信保 → 5P 評等 → 查規定 → 條件建議 → 寫報告 → 合規檢查 → AI 審查員。先讀案件。",
    "get_borrower_profile": "讀借戶概況與關係人，確認是不是本行利害關係人。",
    "check_documents": "依應備文件清單檢查文件是否齊全；不齊就不往下做徵信。",
    "get_external_checks": "查模擬聯徵與外部資料（只用在本案）。",
    "analyze_financials": "做 3 年財務分析（比率由程式算）。",
    "analyze_bank_relationship": "看本行往來實績：入帳、餘額、既有貸款。",
    "cross_validate": "三流交叉驗證：財報、401 銷項、本行入帳互相比對。",
    "estimate_credit_need": "依營運週期試算合理的週轉金上限與營授比。",
    "evaluate_collateral": "評估擔保品放款值與信保條件。",
    "score_credit": "做 5P 評估與內部評等。",
    "search_bank_docs": "查示範銀行的授信內規，寫規定要標出處。",
    "propose_terms": "產生授信條件建議（是建議，不是核准）。",
    "write_section": "把這一段寫進授信報告（數字只用工具結果）。",
    "check_credit_compliance": "跑授信合規檢查（純程式規則）。",
    "request_ai_review": "合規檢查沒有 BLOCK：請 AI 審查員（獨立、只讀）審查。",
    "update_credit_case": "RM 已同意改條件：記下新的案件條件，再重算。",
    "submit_credit_case": "條件都滿足：送審查部前會跳確認卡，請 RM 確認。",
}


def _money(x: Any) -> str:
    return f"NT${int(round(x or 0)):,}"


def _pct(x: Any) -> str:
    return f"{(x or 0) * 100:.1f}%"


class CreditScript:
    def __init__(self, system: str, messages, tools):
        self.system = system
        self.messages, self.tools_list = messages, tools
        self.question, self.calls, self.results = _current_turn(messages)
        self.n = len(messages)

    # ---- 讀這一輪的工具結果 ----
    def done(self, name: str) -> list[tuple[dict, dict]]:
        return [(c, _load(self.results[c["id"]])) for c in self.calls if c["name"] == name and c["id"] in self.results]

    def last(self, name: str) -> dict:
        d = self.done(name)
        return d[-1][1] if d else {}

    def count(self, name: str) -> int:
        return len(self.done(name))

    def last_failed(self) -> tuple[bool, str, str]:
        if not self.calls:
            return False, "", ""
        c = self.calls[-1]
        r = self.results.get(c["id"])
        if r and r.get("is_error"):
            return True, c["name"], _load(r).get("error", "未知錯誤")
        return False, "", ""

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

    def citation(self, prefer: str = "") -> str:
        """知識庫結果給模型時包成 <documents>（不是 JSON），段落 id 直接從原文抓。"""
        for c in self.calls:
            if c["name"] == "search_bank_docs" and c["id"] in self.results:
                raw = str(self.results[c["id"]].get("content") or "")
                for pid in re.findall(r'<passage id="([^"]+)"', raw):
                    if not prefer or pid.startswith(prefer):
                        return pid
        return ""

    def written(self) -> set[str]:
        return {c["input"]["section_id"] for c, r in self.done("write_section") if r.get("status") != "rejected"}

    # ---- 主流程 ----
    def next(self) -> LLMResponse:
        q = self.question
        failed, tool, err = self.last_failed()
        if failed and tool != "write_section":
            return self.reply(f"這一步沒有成功：{err}\n請 RM 確認後再試一次。")
        if any(w in q for w in ANSWERED_WORDS):
            return self.after_review()
        if any(w in q for w in SUBMIT_WORDS):
            return self.submit()
        if any(w in q for w in SECURED_WORDS):
            return self.secured()
        if any(w in q for w in REPORT_WORDS):
            return self.full()
        if "search_bank_docs" in {t.name for t in self.tools_list}:
            from .mock_wealth import WealthScript
            return WealthScript(self.system, self.messages, self.tools_list).knowledge()
        return self.reply("（離線示範模式）我可以幫 RM 做授信報告：文件齊備、財務分析、三流交叉驗證、額度試算、5P 評等、"
                          "合規檢查與 AI 審查員提問。試試看：「幫我做這件的授信報告」。")

    # ---- 完整報告 ----
    def analysis(self) -> LLMResponse | None:
        if not self.done("get_credit_case"):
            return self.call("get_credit_case", {})
        for name in ANALYSIS:
            if not self.done(name):
                return self.call(name, {})
            r = self.last(name)
            if name == "check_documents" and not r.get("complete"):
                return self.missing_docs(r)
            if name == "get_external_checks" and r.get("stop"):
                return self.reply(f"這個案件不能承作：{r.get('stop_reason') or r['stop']}\n我先停在這裡，不寫授信報告。")
        return None

    def searches(self) -> LLMResponse | None:
        borrower = self.last("get_borrower_profile")
        queries = [f"{borrower.get('industry_label', '')} 產業概況", "週轉金 核給 營運週期 營授比", "核決權限表"]
        if borrower.get("is_interested_party"):
            queries.append("利害關係人 無擔保授信 限制")
        asked = [c["input"].get("query") for c in self.calls if c["name"] == "search_bank_docs"]
        for qq in queries:
            if qq not in asked:
                return self.call("search_bank_docs", {"query": qq})
        return None

    def full(self) -> LLMResponse:
        step = self.analysis() or self.searches()
        if step:
            return step
        if not self.done("propose_terms"):
            return self.call("propose_terms", {}, thought="第一版條件先照申請金額提出，交給合規檢查確認。")
        return self.write_and_check()

    def write_and_check(self, order: tuple[str, ...] = FIRST_WRITE) -> LLMResponse:
        checks = [r for _, r in self.done("check_credit_compliance")]
        if not checks:
            for sid in order:
                if sid not in self.written():
                    return self.write(sid)
            return self.call("check_credit_compliance", {})
        last = checks[-1]
        edited = self.edited_since_last_check()
        if last.get("block_count") and not edited:
            return self.fix(last)
        need_fix = [sid for sid in ("c1_summary", "c7_need", "c12_terms") if self.count("propose_terms") > 1
                    and sid not in self.written_after("propose_terms")]
        if need_fix:
            return self.write(need_fix[0])
        if edited:
            return self.call("check_credit_compliance", {}, thought="條件或段落改過了，再跑一次合規檢查。")
        if last.get("unaddressed_warns"):
            return self.write("c13_compliance", warns=last["unaddressed_warns"])
        if not self.done("request_ai_review"):
            return self.call("request_ai_review", {})
        return self.final()

    def written_after(self, tool: str) -> set[str]:
        idx = max((i for i, c in enumerate(self.calls) if c["name"] == tool), default=-1)
        return {c["input"]["section_id"] for i, c in enumerate(self.calls)
                if i > idx and c["name"] == "write_section" and c["id"] in self.results
                and _load(self.results[c["id"]]).get("status") != "rejected"}

    def edited_since_last_check(self) -> bool:
        idx = max((i for i, c in enumerate(self.calls) if c["name"] == "check_credit_compliance"), default=-1)
        return any(c["name"] in ("write_section", "propose_terms", "update_credit_case") and c["id"] in self.results
                   and _load(self.results[c["id"]]).get("status") != "rejected" and not _load(self.results[c["id"]]).get("error")
                   for c in self.calls[idx + 1:])

    def fix(self, check: dict) -> LLMResponse:
        blocks = check.get("blocks", [])
        if "R-C04" in blocks:
            borrower = self.last("get_borrower_profile")
            cid = self.citation("KB-CR-05") or self.citation()
            ref = f"[{cid}]" if cid else ""
            return self.reply(
                f"合規檢查擋下：{borrower.get('name', '借戶')} 是本行利害關係人（負責人與本行職員有親屬關係），"
                f"依規定**不能承作無擔保授信**（R-C04）{ref}。\n\n"
                "這個條件要由客戶與 RM 決定，我不會自行更改。可行的選項：\n"
                "1. 請客戶提供十足擔保（例如定存質押），改成擔保授信；條件不得優於同類授信對象，我會再跑一次檢查。\n"
                "2. 不在本行承作，請客戶改洽其他銀行。\n\n"
                "請 RM 跟客戶確認後告訴我，例如「客戶同意以定存質押」。")
        if "R-C08" in blocks and self.count("propose_terms") < 3:
            need = self.last("estimate_credit_need")
            amount = int(math.floor((need.get("wc_cap") or 0) * 1.1 / 100_000) * 100_000)
            if amount > 0:
                return self.call("propose_terms", {"amount": amount},
                                 thought="合規檢查擋下 R-C08：申請額度超過營運週轉金上限 150%。把建議額度降到上限附近再檢查。")
        if any(b == "R-C13" or b == "R-C14" for b in blocks) and not self.written_after("check_credit_compliance"):
            return self.reply("合規檢查擋下段落文字（" + "、".join(blocks) + "），請 RM 在「報告」分頁修改後再檢查。")
        return self.reply("合規檢查還有 BLOCK：" + "、".join(blocks) + "。我先停在這裡，請 RM 決定怎麼處理。")

    def missing_docs(self, docs: dict) -> LLMResponse:
        if not self.done("search_bank_docs"):
            return self.call("search_bank_docs", {"query": "企業授信應備文件清單 缺件 不予辦理徵信"})
        cid = self.citation("KB-CR-03") or self.citation()
        ref = f"[{cid}]" if cid else ""
        lines = [f"{self.last('get_credit_case').get('borrower_name', '借戶')} 的文件還不齊，依應備文件清單{ref}，"
                 "**資料不齊不辦理徵信**，所以我先停在這一步，不做財務分析、也不寫報告。缺件清單："]
        for m in docs.get("missing", []):
            lines.append(f"- {m['code']} {m['name']}：{m.get('reason', '')}")
        lines.append("\n請 RM 通知客戶補件；補齊後跟我說，我再接著做。")
        return self.reply("\n".join(lines))

    # ---- 段落模板（數字一律來自工具結果） ----
    def write(self, sid: str, warns: list[str] | None = None, extra: str = "") -> LLMResponse:
        text, addresses = self.section_text(sid, warns or [], extra)
        rejected = [r for c, r in self.done("write_section")
                    if c["input"].get("section_id") == sid and r.get("status") == "rejected"]
        if rejected:  # 上一次被段落檢查退回：拿掉被點名的數字；退回兩次就改成不含數字的保守寫法，不會一直重試
            for prob in rejected[-1].get("problems", []):
                if prob.get("kind") == "number" and prob.get("text"):
                    text = text.replace(prob["text"], "")
            if len(rejected) >= 2:
                text = "本段數字見上方表格，文字說明待 RM 補充。"
        return self.call("write_section", {"section_id": sid, "text": text, "addresses": addresses})

    def section_text(self, sid: str, warns: list[str], extra: str) -> tuple[str, list[str]]:
        case = (self.last("get_credit_case") or {}).get("case") or {}
        b = self.last("get_borrower_profile")
        fin, rel = self.last("analyze_financials"), self.last("analyze_bank_relationship")
        cv, need = self.last("cross_validate"), self.last("estimate_credit_need")
        score, terms = self.last("score_credit"), self.last("propose_terms")
        col, ext = self.last("evaluate_collateral"), self.last("get_external_checks")
        if sid == "c1_summary":
            return (f"{b.get('name', '')} 申請{case.get('purpose_text', '')} {_money(case.get('requested_amount'))}"
                    f"（{case.get('tenor_months')} 個月，{'擔保' if case.get('secured') else '無擔保'}）。"
                    f"依營運週期試算，週轉金建議上限 {_money(need.get('wc_cap'))}；本報告建議額度 {_money(terms.get('amount'))}，"
                    f"內部評等 {score.get('rating')}，核決層級為{terms.get('approval_level', '')}。"
                    f"交叉驗證疑點 high {cv.get('high_count', 0)} 項、medium {cv.get('medium_count', 0)} 項，已在第 6 段逐項說明。"
                    "以上為授信建議，核貸與否由審查部決定。", [])
        if sid == "c2_borrower":
            ip = ("負責人與本行職員有親屬關係，屬本行利害關係人，授信條件須依利害關係人內規辦理。"
                  if b.get("is_interested_party") else "經查不是本行利害關係人。")
            return (f"{b.get('name', '')}，{b.get('industry_label', '')}，資本額 {_money(b.get('capital'))}，"
                    f"員工 {b.get('employees')} 人。{b.get('history', '')}。{ip}"
                    f"模擬聯徵與外部資料：{'；'.join(ext.get('warnings', [])) or '沒有重大負面紀錄'}。", [])
        if sid == "c3_business":
            cid = self.citation("KB-IND")
            ref = f"[{cid}]" if cid else ""
            return (f"借戶屬{b.get('industry_label', '')}，產業概況與展望依示範銀行產業概況文件{ref}；"
                    "營運模式與上下游待 RM 訪談後補充。", [])
        if sid == "c4_financials":
            ys = fin.get("years") or [{}]
            y, p = ys[-1], (ys[-2] if len(ys) > 1 else ys[-1])
            return (f"最近一年流動比率 {y.get('current_ratio')}、負債比 {_pct(y.get('debt_ratio'))}、"
                    f"營收成長 {_pct(y.get('revenue_growth'))}、毛利率 {_pct(y.get('gross_margin'))}。"
                    f"應收帳款收現天數由 {p.get('dso')} 天變成 {y.get('dso')} 天，營運週轉天數 {y.get('cycle_days')} 天。"
                    + ("財務提醒：" + "；".join(f.get("message", "") for f in fin.get("flags", [])[:3]) if fin.get("flags") else ""), [])
        if sid == "c5_relationship":
            return (f"本行帳戶入帳 2025 年合計 {_money(rel.get('inflow_2025'))}，比 2024 年 {_money(rel.get('inflow_2024'))} "
                    f"變動 {_pct(rel.get('inflow_growth_2025'))}；最近三個月日均餘額 {_money(rel.get('avg_daily_balance_3m'))}。"
                    f"既有本行貸款 {len(rel.get('loans', []))} 筆，繳款情形見表。", [])
        if sid == "c6_findings":
            lines, ids = [], []
            for f in cv.get("findings", []):
                if f.get("severity") not in ("high", "medium"):
                    continue
                ids.append(f["finding_id"])
                a, bb = f.get("a") or {}, f.get("b") or {}
                causes = "、".join(f.get("possible_causes", [])[:3])
                lines.append(f"{f['finding_id']}（{f['severity']}）{f.get('title', '')}：{a.get('label', '')} {self.num(a.get('value'))}，"
                             f"{bb.get('label', '')} {self.num(bb.get('value'))}，差異 {_pct(f.get('diff_pct'))}。"
                             f"可能原因：{causes}；{extra or '待 RM 查證'}。")
            if not lines:
                return "三流交叉驗證沒有 high 或 medium 疑點。", []
            return "\n".join(lines), ids
        if sid == "c7_need":
            basis = BASIS.get(need.get("revenue_basis"), need.get("revenue_basis", ""))
            over = (f"申請金額是上限的 {_pct(need.get('request_to_cap'))}。" if need.get("request_to_cap") else "")
            return (f"資金用途為{case.get('purpose_text', '')}。預估年營收 {_money(need.get('forecast_revenue'))}（依{basis}），"
                    f"營運週轉天數 {need.get('cycle_days')} 天，營運週轉金需求 {_money(need.get('wc_need'))}，"
                    f"扣除現有短期借款 {_money(need.get('existing_short_debt'))} 與超額現金後，建議上限 {_money(need.get('wc_cap'))}。"
                    f"{over}建議額度 {_money(terms.get('amount'))}，營授比 {_pct(need.get('loan_to_revenue'))}。", [])
        if sid == "c8_repayment":
            dscr = need.get("dscr")
            return ("還款來源為營業收入回收（應收帳款收現）；" +
                    (f"償債保障比率 DSCR {dscr}。" if dscr else "本案為短期週轉金，以營運週期內的收現還款。"), [])
        if sid == "c10_score":
            band = terms.get("rate_band") or score.get("rate_band") or []
            rb = f"，示範利率區間 {band[0]}%～{band[1]}%" if len(band) == 2 else ""
            return (f"5P 總分 {score.get('total')}，內部評等 {score.get('rating')}{rb}。評分表與每項得分理由見下表。", [])
        if sid == "c11_risks":
            ids = "、".join(f["finding_id"] for f in cv.get("findings", []) if f.get("severity") in ("high", "medium"))
            return ("主要風險：" + (f"營收真實性與收款帳戶（{ids}）待查證；" if ids else "") +
                    "營運資金需求可能高估。減緩措施：建議額度不超過營運週轉金上限附近、要求主要收款帳戶移入本行並定期提供 401 申報書。", [])
        if sid == "c12_terms":
            band = terms.get("rate_band") or []
            rb = f"{band[0]}%～{band[1]}%" if len(band) == 2 else "依評等查表"
            conds = "；".join(terms.get("conditions", [])) or "無"
            return (f"建議額度 {_money(terms.get('amount'))}、期限 {terms.get('tenor_months')} 個月、{terms.get('repayment', '')}、"
                    f"示範利率區間 {rb}；承諾條件：{conds}。核決層級：{terms.get('approval_level', '')}。"
                    "以上為建議，不代表核貸決定。", [])
        if sid == "c13_compliance":
            last = self.last("check_credit_compliance")
            msgs = {r["rule_id"]: r.get("message", "") for r in last.get("results", [])}
            lines = [f"{w}：{msgs.get(w, '')}已向 RM 說明，送審時一併提供審查部參考。" for w in warns]
            return "WARN 說明：\n" + "\n".join(lines), list(warns)
        return "", []

    def num(self, v: Any) -> str:
        if isinstance(v, (int, float)) and abs(v) >= 1000:
            return _money(v)
        return str(v)

    def final(self) -> LLMResponse:
        checks = [r for _, r in self.done("check_credit_compliance")]
        rv = self.last("request_ai_review")
        cv = self.last("cross_validate")
        lines = [f"{self.last('get_credit_case').get('borrower_name', '')} 的授信報告草稿完成。"]
        if checks and checks[0].get("block_count"):
            lines.append(f"- 第一版被合規檢查擋下（{'、'.join(checks[0].get('blocks', []))}），已改成建議額度 "
                         f"{_money(self.last('propose_terms').get('amount'))}。")
        if cv.get("findings"):
            lines.append("- 交叉驗證疑點：" + "、".join(f"{f['finding_id']}（{f['severity']}）" for f in cv["findings"]) +
                         "，已寫進第 6 段，標「待 RM 查證」。")
        warns = checks[-1].get("warns", []) if checks else []
        lines.append(f"- 最新一次合規檢查沒有 BLOCK；WARN {'、'.join(warns) or '無'}" + ("，已在第 13 段說明。" if warns else "。"))
        qs = rv.get("questions", [])
        lines.append(f"- AI 審查員提出 {len(qs)} 題（high {rv.get('high_count', 0)} 題）：")
        for q in qs:
            lines.append(f"  - {q['question_id']}（{q['severity']}）{q['question']}")
        lines.append("\n請 RM 在右側「審查員提問」分頁逐題回覆（high 問題沒回覆就不能送審）；我不能替您回答。"
                     "回覆完跟我說「已回覆審查員，請更新報告」。")
        return self.reply("\n".join(lines))

    # ---- RM 回覆審查員之後 ----
    def answers(self) -> list[str]:
        return re.findall(r"RM 回覆：(.+)", self.system)

    def current_amount(self) -> int:
        m = re.search(r"目前建議額度 NT\$([\d,]+)", self.system)
        return int(m.group(1).replace(",", "")) if m else 0

    def after_review(self) -> LLMResponse:
        answers = self.answers()
        if not answers:
            return self.reply("我還沒看到 RM 對審查員問題的回覆。請先在「審查員提問」分頁回覆，再跟我說。")
        if not self.done("get_credit_case"):
            return self.call("get_credit_case", {}, thought="讀 RM 的回覆，依回覆更新第 6 段與條件建議。")
        for name in ("cross_validate", "estimate_credit_need", "score_credit"):
            if not self.done(name):
                return self.call(name, {})
        if not self.done("propose_terms"):
            amount = self.current_amount() or None
            args = {"conditions": ["主要收款帳戶移入本行", "每兩個月提供 401 營業稅申報書"]}
            if amount:
                args["amount"] = amount
            return self.call("propose_terms", args, thought="依 RM 回覆加上承諾條件：主要收款帳戶移入本行、定期提供 401。")
        for sid in ("c6_findings", "c11_risks", "c12_terms"):
            if sid not in self.written():
                extra = "RM 查證回覆：" + "；".join(a.strip() for a in answers[:2]) if sid == "c6_findings" else ""
                return self.write(sid, extra=extra)
        checks = [r for _, r in self.done("check_credit_compliance")]
        if not checks or self.edited_since_last_check():
            return self.call("check_credit_compliance", {})
        last = checks[-1]
        if last.get("block_count"):
            return self.reply("更新後的合規檢查還有 BLOCK：" + "、".join(last.get("blocks", [])) + "，請 RM 決定怎麼處理。")
        if last.get("unaddressed_warns"):
            if "c13_compliance" not in self.written_after("check_credit_compliance"):
                return self.write("c13_compliance", warns=last["unaddressed_warns"])
            return self.call("check_credit_compliance", {})
        if not self.done("submit_credit_case"):
            return self.call("submit_credit_case", {"note": "已依 AI 審查員問題與 RM 回覆更新第 6、12 段"})
        return self.submitted()

    # ---- RM 同意改成擔保（CR-002） ----
    def secured(self) -> LLMResponse:
        if not self.done("get_credit_case"):
            return self.call("get_credit_case", {}, thought="RM 說客戶同意提供擔保：先確認這個借戶有哪些擔保品。")
        if not self.done("update_credit_case"):
            cols = self.last("get_credit_case").get("available_collaterals", [])
            td = [c["collateral_id"] for c in cols if c.get("type") == "定存單"] or [c["collateral_id"] for c in cols[:1]]
            if not td:
                return self.reply("這個借戶在資料裡沒有可用的擔保品，請 RM 提供擔保品資料。")
            return self.call("update_credit_case", {"secured": True, "collateral_ids": td, "reason": self.question})
        for name in ("get_borrower_profile", "check_documents", "estimate_credit_need", "evaluate_collateral", "score_credit",
                     "cross_validate", "get_external_checks"):
            if not self.done(name):
                return self.call(name, {})
        if not self.done("propose_terms"):
            return self.call("propose_terms", {}, thought="改成擔保授信後重新提出條件建議。")
        return self.write_and_check(order=("c1_summary", "c7_need", "c11_risks", "c12_terms"))

    # ---- 送審 ----
    def submit(self) -> LLMResponse:
        if not self.done("submit_credit_case"):
            return self.call("submit_credit_case", {})
        return self.submitted()

    def submitted(self) -> LLMResponse:
        d = self.last("submit_credit_case")
        if d.get("status") == "cancelled_by_user":
            return self.reply("好的，先不送審。需要修改的地方可以在「報告」分頁直接改，或告訴我。")
        return self.reply(f"已送審查部：{d.get('report_id', '')} 狀態改為「待審查部審查」，報告已鎖定。是否核貸由審查部決定。")


def complete(system: str, messages, tools) -> LLMResponse:
    return CreditScript(system, messages, tools).next()


def reviewer_reply(messages) -> LLMResponse | None:
    """mock 的 AI 審查員：題目由固定規則從報告快照產生（credit.reviewer.rule_questions），一樣經過 LLM 閘道。"""
    import json
    from ...credit.reviewer import rule_questions
    from ...credit.store import get_credit_store
    text = messages[-1]["content"] if isinstance(messages[-1]["content"], str) else ""
    try:
        view = json.loads(text)
    except (TypeError, ValueError):
        return None
    body = json.dumps({"questions": rule_questions(view, get_credit_store().policy)}, ensure_ascii=False)
    return LLMResponse(content=[{"type": "text", "text": body}], text=body, stop_reason="end_turn",
                       provider="mock", model="mock-reviewer-rules")
