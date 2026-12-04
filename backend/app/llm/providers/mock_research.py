"""流程 E 的離線 mock 劇本（F-174，README 17.7）。mock provider 呼叫 dispatch()：工具清單有 check_research 走撰寫劇本；
沒有工具且系統提示詞有【AI 審稿員】走審稿員（規則題目，一樣經 LLM 閘道）。其他回 None（交回原本的分派）。

RS-2026-11 劇本（「起草」）：get_market_snapshot → detect_moves → get_news → get_macro → make_chart × 3
  → propose_house_view（投資等級債 中立→加碼 3 個證據；新興股 中立→減碼只給 1 個證據）
  → write_report_section s1～s7（s2 第一版觀點寫「美股科技指數年底可望上看新高」）
  → check_research（R-RS04 BLOCK；R-RS06 只提醒，F-375）→ 新興股補證據、s2 改寫 → 再檢查通過 → 停在預覽。
「審稿」：request_research_review；「客戶版」：make_client_version；「發布」：publish_report（確認卡）。
其他問題（有 search_bank_docs 時）：照流程 B 的知識問答。段落文字是模板，數字與出處一律取自工具結果。
"""
from __future__ import annotations

import json

from ..types import LLMResponse, ToolCall
from .mock_provider import _current_turn, _load

DRAFT_WORDS = ("起草", "月報", "寫報告")
FORECAST_SENTENCE = "美股科技指數年底可望上看新高。"
CHARTS = ("returns", "zscore", "cumulative")
SECTIONS = ("s1", "s2", "s3", "s4", "s5", "s6", "s7")
THOUGHTS = {
    "get_market_snapshot": "計畫：市場快照 → 顯著變動 → 新聞與總經 → 圖表 → 觀點表 → 撰寫 → 規則檢查。先取市場快照（程式計算）。",
    "detect_moves": "找出本月的顯著變動（偏離 2 個標準差）。",
    "get_news": "查本月新聞與事件，寫事實句要標出處。",
    "get_macro": "查總經數據（CPI、政策利率、出口…）。",
    "make_chart": "產生圖表規格（數字來自程式計算）。",
    "propose_house_view": "跟上月比，提出資產觀點表；變更的要附理由與證據。",
    "write_report_section": "寫這一段：事實區每句標出處，觀點區用謹慎用語。",
    "check_research": "跑規則檢查（純程式 R-RS01～R-RS10）。",
    "request_research_review": "請 AI 審稿員（唯讀）挑毛病。",
    "make_client_version": "從理專版產生客戶版，並自動送法遵審查。",
    "publish_report": "條件都滿足：送研究主管發布，會跳確認卡，只有研究主管能確認。",
}


def _pct(x) -> str:
    return f"{(x or 0) * 100:+.1f}%"


class ResearchScript:
    def __init__(self, system: str, messages, tools):
        self.system, self.messages, self.tools = system, messages, tools
        self.question, self.calls, self.results = _current_turn(messages)
        self.n = len(messages)

    # ---- 讀這一輪的工具結果 ----
    def done(self, name: str) -> list[tuple[dict, dict]]:
        return [(c, _load(self.results[c["id"]])) for c in self.calls if c["name"] == name and c["id"] in self.results]

    def last(self, name: str) -> dict:
        d = self.done(name)
        return d[-1][1] if d else {}

    def call(self, name: str, args: dict, thought: str | None = None) -> LLMResponse:
        call_id = f"mock_{self.n}_{name}_{len(self.calls)}"
        text = thought if thought is not None else THOUGHTS.get(name, "")
        content = ([{"type": "text", "text": text}] if text else []) + [{"type": "tool_use", "id": call_id, "name": name, "input": args}]
        return LLMResponse(content=content, text=text, tool_calls=[ToolCall(call_id, name, args)], stop_reason="tool_use",
                           provider="mock", model="mock-script-v1")

    @staticmethod
    def reply(text: str) -> LLMResponse:
        return LLMResponse(content=[{"type": "text", "text": text}], text=text, stop_reason="end_turn", provider="mock",
                           model="mock-script-v1")

    def last_error(self) -> tuple[str, str] | None:
        if not self.calls:
            return None
        c = self.calls[-1]
        r = self.results.get(c["id"])
        if r and r.get("is_error"):
            return c["name"], _load(r).get("error", "未知錯誤")
        return None

    # ---- 分派 ----
    def next(self) -> LLMResponse:
        q = self.question
        err = self.last_error()
        if err and err[0] not in ("write_report_section",):
            return self.reply(f"這一步沒有成功（{err[0]}）：{err[1]}\n請研究員確認後再試一次。")
        if "發布" in q:
            return self.publish()
        if "客戶版" in q:
            return self.single("make_client_version", self.client_reply)
        if "審稿" in q:
            return self.single("request_research_review", self.review_reply)
        if any(w in q for w in DRAFT_WORDS):
            return self.draft()
        if any(t.name == "search_bank_docs" for t in self.tools):
            from .mock_wealth import WealthScript
            return WealthScript(self.system, self.messages, self.tools).knowledge()
        return self.reply("我可以幫研究員起草市場月報：市場快照、顯著變動、新聞與總經、圖表、觀點表、撰寫、規則檢查，"
                          "再請 AI 審稿員挑毛病、產生客戶版送法遵、送主管發布。試試看：「請起草 RS-2026-11 市場月報」。")

    def single(self, tool: str, compose) -> LLMResponse:
        if not self.done(tool):
            return self.call(tool, {})
        return self.reply(compose(self.last(tool)))

    # ---- 起草 ----
    def news(self, asset_class: str) -> list[str]:
        return [n["news_id"] for n in self.last("get_news").get("news", []) if asset_class in (n.get("asset_classes") or [])]

    def row(self, series_id: str) -> dict:
        return next((r for r in self.last("get_market_snapshot").get("rows", []) if r["series_id"] == series_id), {})

    def views(self, em_evidence: int) -> list[dict]:
        ig, em = self.news("ig_bond")[:3], self.news("em_equity")[:em_evidence]
        return [{"asset_class": "ig_bond", "view": "overweight", "reason": "降息預期升溫、公債殖利率走低，投資等級債利差收斂。", "evidence": ig},
                {"asset_class": "em_equity", "view": "underweight", "reason": "新興國家財政與貨幣壓力升高，資金流出。", "evidence": em}]

    def draft(self) -> LLMResponse:
        for name, args in (("get_market_snapshot", {}), ("detect_moves", {}), ("get_news", {}), ("get_macro", {})):
            if not self.done(name):
                return self.call(name, args)
        made = {c["input"].get("preset") for c, _ in self.done("make_chart")}
        for p in CHARTS:
            if p not in made:
                return self.call("make_chart", {"preset": p})
        if not self.done("propose_house_view"):
            return self.call("propose_house_view", {"views": self.views(em_evidence=1)})
        written = {c["input"]["section_id"] for c, r in self.done("write_report_section") if r.get("status") != "rejected"}
        checks = [r for _, r in self.done("check_research")]
        if not checks:
            for sid in SECTIONS:
                if sid not in written:
                    return self.write(sid, first=True)
            return self.call("check_research", {})
        last = checks[-1]
        if not last.get("block_count"):
            return self.reply(self.draft_reply(checks))
        if len(checks) >= 3:
            return self.reply("規則檢查修正 3 輪後還有 BLOCK：" + "、".join(last.get("blocks", [])) + "。我先停在這裡，請研究員在報告上修改。")
        idx = max(i for i, c in enumerate(self.calls) if c["name"] == "check_research")
        after = [c for c in self.calls[idx + 1:]]
        blocks = last.get("blocks", [])
        # F-375：R-RS06 降成 INFO 不再擋，但 Agent 照樣補足證據（看 results 裡 R-RS06 有沒有 fail）
        rs06 = "R-RS06" in blocks or any(x.get("rule_id") == "R-RS06" and x.get("status") == "fail"
                                         for x in last.get("results", []))
        if rs06 and not any(c["name"] == "propose_house_view" for c in after):
            return self.call("propose_house_view", {"views": self.views(em_evidence=3)},
                             thought="R-RS06：新興股改為減碼只有 1 個證據，補到 3 個（新聞 ID）。")
        if "R-RS04" in blocks and not any(c["name"] == "write_report_section" and c["input"].get("section_id") == "s2" for c in after):
            return self.write("s2", first=False, thought="R-RS04：第 2 段有價位預測（上看），改成不預測點位的寫法。")
        if after:
            return self.call("check_research", {}, thought="改好了，再跑一次規則檢查。")
        return self.reply("規則檢查還有 BLOCK：" + "、".join(blocks) + "，這些要由研究員判斷怎麼改。")

    def write(self, sid: str, first: bool, thought: str | None = None) -> LLMResponse:
        fact, view = self.section_text(sid, first)
        return self.call("write_report_section", {"section_id": sid, "fact_text": fact, "view_text": view}, thought)

    def section_text(self, sid: str, first: bool) -> tuple[str, str]:
        ig, us, gov = self.row("GL_IG"), self.row("US_EQ"), self.row("GL_GOV")
        fid = lambda row, m: (row.get("fact_ids") or {}).get(m, "")  # noqa: E731
        macro = {m["indicator_id"]: m for m in self.last("get_macro").get("indicators", [])}
        cpi = next((m for m in macro.values() if "CPI" in m["name"]), None)
        moves = self.last("detect_moves").get("moves", [])
        ig_news, em_news = self.news("ig_bond"), self.news("em_equity")
        news = {n["news_id"]: n for n in self.last("get_news").get("news", [])}
        if sid == "s1":
            pts = [f"{ig.get('name', '')}本月 {_pct(ig.get('return_1m'))} [{fid(ig, '1M')}]。"]
            if moves:
                pts.append(f"顯著變動：{moves[0]['label']} [{moves[0]['move_id']}]。")
            if cpi:
                pts.append(f"{cpi['name']}最新 {cpi['latest']}%，前值 {cpi['previous']}% [{cpi['indicator_id']}]。")
            return "\n".join(pts), ""
        if sid == "s2":
            fact = (f"{ig.get('name', '')}本月 {_pct(ig.get('return_1m'))}，年初至今 {_pct(ig.get('return_ytd'))} [{fid(ig, '1M')}][{fid(ig, 'YTD')}]。"
                    f"{gov.get('name', '')}本月 {_pct(gov.get('return_1m'))} [{fid(gov, '1M')}]。"
                    f"{us.get('name', '')}本月 {_pct(us.get('return_1m'))} [{fid(us, '1M')}]。")
            view = "我們認為降息預期是本月債券走強的主要原因，後續仍要觀察通膨數據。"
            return fact, (view + FORECAST_SENTENCE) if first else view + "股市評價偏高，我們認為後續波動可能加大。"
        if sid == "s3":
            lines = []
            if cpi:
                lines.append(f"{cpi['name']}最新 {cpi['latest']}%，前值 {cpi['previous']}% [{cpi['indicator_id']}]。")
            for nid in ig_news[:2]:
                lines.append(f"{news[nid]['title']} [{nid}]。")
            return "\n".join(lines), "我們認為通膨仍有黏性，降息步調可能放緩。"
        if sid == "s4":
            lines = []
            for m in moves:
                cause = next((n for n in ig_news if m.get("series_ids") and "GOV" in m["series_ids"][0]), None)
                lines.append(f"{m['label']}，可能與「{news[cause]['title']}」有關 [{m['move_id']}][{cause}]。" if cause
                             else f"{m['label']}，原因待觀察 [{m['move_id']}]。")
            return "\n".join(lines) or "本月沒有顯著變動。", ""
        if sid == "s5":
            return "", ("我們認為降息循環啟動，投資等級債由中立調為加碼；新興國家財政與貨幣壓力升高，新興股由中立調為減碼。"
                        "其他資產維持上月觀點。")
        if sid == "s6":
            return ("風險情境以標準平衡組合回放歷史與假設情境，各情境結果見本段表格 [ST-H2022][ST-S-EQ30]。",
                    "我們認為利率急升與股市大幅修正仍是主要風險，配置宜分散。")
        if sid == "s7":
            return "", ("1. 說明本月債券走強與降息預期的關係，並提醒通膨仍有變數。\n2. 新興股波動可能加大，依客戶風險屬性調整。\n"
                        "3. 提醒客戶過去績效不代表未來表現。")
        return "", ""

    def draft_reply(self, checks: list[dict]) -> str:
        lines = ["RS-2026-11 市場月報草稿完成，停在報告預覽。"]
        first = checks[0]
        if first.get("block_count"):
            lines.append(f"- 第一版被規則檢查擋下（{'、'.join(first.get('blocks', []))}），已修正：新興股減碼補足證據、第 2 段刪掉價位預測。")
        hv = self.last("propose_house_view").get("house_view", {}).get("items", [])
        ch = [i for i in hv if i.get("changed")]
        if ch:
            lines.append("- 觀點變更：" + "、".join(f"{i['label']} {i['prev_view_label']}→{i['view_label']}（證據 {len(i['evidence'])} 個）" for i in ch))
        lines.append(f"- 最新規則檢查（第 {checks[-1].get('round')} 次）沒有 BLOCK；WARN {checks[-1].get('warn_count', 0)}。")
        lines.append("\n請研究員審閱後按「AI 審稿」。")
        return "\n".join(lines)

    # ---- 其他按鈕 ----
    @staticmethod
    def review_reply(d: dict) -> str:
        qs = d.get("questions", [])
        lines = [f"AI 審稿員提出 {len(qs)} 題（high {d.get('high_count', 0)} 題）："]
        lines += [f"- {q['q_id']}（{q['severity']}）{q['question']}" for q in qs]
        lines.append("\n請研究員在「審稿意見」分頁逐題回覆（high 沒處理就不能送發布）；我不能替您回答。")
        return "\n".join(lines)

    @staticmethod
    def client_reply(d: dict) -> str:
        c = d.get("compliance", {})
        return (f"客戶版已產生並送法遵：{c.get('case_id')}" + ("（法遵：修改後同意，客戶版已換成修訂稿）。" if c.get("status") == "signed"
                                                       else "（待法遵核決）。") + "\n客戶版沒有理專面談重點，已加上投資警語。")

    def publish(self) -> LLMResponse:
        if not self.done("publish_report") and not any(c["name"] == "publish_report" for c in self.calls):
            return self.call("publish_report", {"note": "規則檢查通過、審稿 high 已處理、客戶版法遵已核決"})
        d = self.last("publish_report")
        if d.get("status") == "cancelled_by_user":
            return self.reply("研究主管取消了發布，報告維持原狀態。")
        if d.get("status") == "published":
            return self.reply(f"{d.get('report_id')} 已發布並鎖定；理專版已加入知識庫（{'、'.join(d.get('kb_passages', [])[:3])}…），"
                              "流程 B 的 Agent 可以引用，理專首頁會出現公告。")
        return self.reply("還不能發布：" + str(d.get("error", "")))


def reviewer_reply(messages) -> LLMResponse | None:
    """mock 的 AI 審稿員：題目由固定規則從報告快照產生（research_workbench.rule_questions），一樣經過 LLM 閘道。"""
    from ...research.store import get_store
    from ...tools.research_workbench import rule_questions
    text = messages[-1]["content"] if isinstance(messages[-1]["content"], str) else ""
    try:
        view = json.loads(text)
    except (TypeError, ValueError):
        return None
    qs = rule_questions(view, get_store().policy.get("review_questions"))
    body = json.dumps({"questions": [{"question_id": q["q_id"], "severity": q["severity"], "section_id": q["section_id"],
                                      "question": q["question"], "evidence": q["evidence"]} for q in qs]}, ensure_ascii=False)
    return LLMResponse(content=[{"type": "text", "text": body}], text=body, stop_reason="end_turn", provider="mock",
                       model="mock-reviewer-rules")


def dispatch(system: str, messages, tools) -> LLMResponse | None:
    """mock_provider 的分派要加這一段（放在流程 A／B 判斷之前）：
        from .mock_research import dispatch as research_dispatch
        r = research_dispatch(system, messages, tools)
        if r is not None:
            return r
    """
    from ...workflows.research_report import MARKER
    if not tools and MARKER in (system or ""):
        return reviewer_reply(messages)
    if any(t.name == "check_research" for t in tools):
        return ResearchScript(system, messages, tools).next()
    return None
