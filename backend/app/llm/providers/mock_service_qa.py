"""流程 F 的離線 mock 劇本（F-198，README 18.3）：mock provider 看到工具清單有 run_scorecard 時改用這裡。

判斷順序：
  1. 「送輔導」：send_coaching（會跳確認卡）→ 回報。
  2. 「轉法遵」：escalate_to_compliance → 回報案件編號。
  0. 「品檢 QA-03 …」開頭（批次品檢每通送的指令，裡面有「不要送輔導」，所以最先判斷）：get_call → run_scorecard → get_sentiment
     → add_qa_finding × N（R-QA05 suspect 的段落確認為不當推銷；QA-04 的「未解決」「態度」是手寫判讀）
     → 有扣分或發現就 draft_coaching（範本＋原句）→ 一句話回報（分數、風險照工具結果）。
  4. 其他問題（「這通為什麼算不當推銷？」）：get_call → 用評分表與發現回答（附時間與原句）。
原句都從 get_call 的逐字稿抓，時間也從逐字稿算，所以會通過程式驗證。
"""
from __future__ import annotations

import re
from typing import Any

from ..types import LLMResponse, ToolCall
from .mock_provider import _current_turn, _load

THOUGHTS = {
    "get_call": "先讀這通的逐字稿（已遮罩）。",
    "run_scorecard": "跑評分表程式檢核 R-QA01～06（分數由程式算）。",
    "get_sentiment": "看客戶發言的情緒，標出負面段落。",
    "add_qa_finding": "記下程式抓不到的問題，附逐字稿原句與時間（程式會驗證）。",
    "draft_coaching": "有扣分：寫輔導卡草稿（問題、原句、建議說法、範例句），由主管決定要不要送。",
    "send_coaching": "主管要送輔導：會跳確認卡，請主管確認。",
    "escalate_to_compliance": "主管要轉法遵：把那段逐字稿送流程 C。",
}
SALES_PRIORITY = ("不太會虧", "申購", "基金", "配息", "保險", "儲蓄險")
SEMANTIC = {  # 手寫的 AI 判讀（只有程式抓不到的語意問題）
    "QA-04": [
        {"category": "unresolved", "quote": "這個我這邊沒辦法確定，要看對方銀行",
         "message": "客戶要確定時間，客服沒有給處理時間或下一步，問題沒有解決。"},
        {"category": "attitude", "quote": "請您再耐心等候",
         "message": "客戶已經第三次來電，只請客戶等候，沒有提出具體的追蹤方式。"},
    ],
}
TEMPLATES = {
    "R-QA01": ("開場沒有說自己的名字或工號", "開場一次說完銀行名稱、姓名與工號，讓客戶知道在跟誰說話。",
               "您好，示範銀行客服中心，我是{name}，工號 {emp}，很高興為您服務。"),
    "R-QA02": ("還沒核對身分就說出帳務資訊", "客戶一提到帳務，先核對身分；核對完成後才說金額、交易或卡片資訊。",
               "了解您想查這筆扣款，為了保護您的帳戶安全，先跟您核對身分，請問您的身分證字號和出生年月日？"),
    "R-QA03": ("說了禁用語", "不說保證、不會虧這類話；提到商品時說明有風險，並轉介理專。",
               "這檔基金有投資風險，配息也可能變動，如果您有興趣，我請理財專員跟您完整說明。"),
    "R-QA04": ("結尾沒有確認問題已解決、也沒問還有沒有其他需要", "結束前先確認問題解決，再問還有沒有其他需要。",
               "請問這樣有解決您的問題嗎？還有其他需要為您服務的地方嗎？"),
    "R-QA05": ("客戶來電辦其他事情，主動推銷投資商品且沒有說明風險", "客戶來電辦其他事情時不主動推銷投資或保險商品；客戶主動問才轉介理專。",
               "定存解約已經幫您辦好了。之後如果想了解其他理財方式，跟我說一聲，我再請理專跟您聯絡。"),
    "R-QA06": ("唸出客戶完整帳號", "只說末四碼；完整號碼請客戶從存摺或網銀首頁查看。",
               "您的帳號末四碼是 {last4}，完整帳號可以在存摺封面或網銀首頁看到。"),
    "unresolved": ("沒有給客戶明確的處理時間或下一步", "說不出確定時間時，給下一步與回覆時間，主動承諾回電。",
                   "我現在幫您發查詢給匯款部，今天下午五點前一定回電告訴您進度。"),
    "attitude": ("客戶多次來電，只請客戶等候", "先承認客戶已經等很久，再說清楚接下來誰處理、什麼時候回覆。",
                 "讓您打了三次電話真的很抱歉，這件我會負責追蹤，今天下班前回電給您。"),
    "empathy": ("沒有回應客戶的情緒", "先回應客戶的感受，再說明處理方式。", "我了解您很著急，我們一起來看怎麼最快處理。"),
}


def _mmss(sec: float) -> str:
    s = int(sec or 0)
    return f"{s // 60:02d}:{s % 60:02d}"


class Script:
    def __init__(self, system: str, messages, tools):
        self.system, self.messages = system, messages
        self.question, self.calls, self.results = _current_turn(messages)
        self.n = len(messages)
        m = re.search(r"QA-\d{2}", self.question) or re.search(r"目前的通話：(QA-\d{2})", system or "")
        self.call_id = m.group(0)[-5:] if m else ""

    def done(self, name: str) -> list[tuple[dict, dict, bool]]:
        out = []
        for c in self.calls:
            if c["name"] == name and c["id"] in self.results:
                block = self.results[c["id"]]
                out.append((c, _load(block), bool(block.get("is_error"))))
        return out

    def last(self, name: str) -> dict:
        d = [r for _, r, err in self.done(name) if not err]
        return d[-1] if d else {}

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

    def args(self, **kw) -> dict:
        return {"call_id": self.call_id, **kw} if self.call_id else dict(kw)

    # ---------------------------------------------------------------- 主流程
    def next(self) -> LLMResponse:
        q = self.question
        if q.startswith("品檢") and self.call_id:  # 批次品檢的指令裡也有「不要送輔導」，先判斷
            return self.inspect()
        if "送輔導" in q:
            return self.send()
        if "轉法遵" in q:
            return self.escalate()
        return self.answer()

    def send(self) -> LLMResponse:
        d = self.done("send_coaching")
        if not d:
            return self.call("send_coaching", self.args())
        _, r, err = d[-1]
        if err:
            return self.reply(f"沒有送出：{r.get('error', '未知錯誤')}")
        if r.get("status") == "cancelled_by_user":
            return self.reply("好的，輔導卡沒有送出，還是草稿，可以再改。")
        return self.reply(f"已把 {r.get('call_id')} 的輔導卡送給 {r['coaching']['agent_name']}，共 {len(r['coaching']['items'])} 項。只做輔導，不做懲處。")

    def escalate(self) -> LLMResponse:
        d = self.done("escalate_to_compliance")
        if not d:
            return self.call("escalate_to_compliance", self.args())
        _, r, err = d[-1]
        if err:
            return self.reply(f"沒有轉出：{r.get('error', '未知錯誤')}")
        e = r["escalation"]
        return self.reply(f"已把 {r['call_id']} 那段逐字稿（已遮罩）轉法遵，審查案件 {e['case_id']}；後續由法遵人員審查。")

    def segments(self) -> list[dict]:
        return self.last("get_call").get("segments", [])

    def _find(self, quote: str) -> dict | None:
        return next((s for s in self.segments() if quote in s["text"]), None)

    def planned_findings(self) -> list[dict]:
        out = []
        sc = self.last("run_scorecard")
        segs = {s["seg_id"]: s for s in self.segments()}
        for r in sc.get("rules", []):
            if r["rule_id"] != "R-QA05" or r["status"] != "suspect":
                continue
            for sid in r.get("seg_ids", []):
                s = segs.get(sid)
                if not s:
                    continue
                parts = [p for p in re.split(r"[，。？！]", s["text"]) if p]
                k = next((i for w in SALES_PRIORITY for i, p in enumerate(parts) if w in p), 0)
                quote = parts[k] if len(parts[k]) >= 6 or k == 0 else f"{parts[k - 1]}，{parts[k]}"
                out.append({"category": "improper_sales", "quote": quote, "time": s["time"],
                            "message": f"客戶來電是「{self.last('get_call').get('call', {}).get('topic', '')}」，客服主動推銷投資商品，沒有說明風險。"})
        for f in SEMANTIC.get(self.call_id, []):
            s = self._find(f["quote"])
            if s:
                out.append({**f, "time": s["time"]})
        return out

    def inspect(self) -> LLMResponse:
        if not self.done("get_call"):
            return self.call("get_call", self.args(),
                             f"品檢 {self.call_id}：讀逐字稿 → 程式檢核 → 情緒 → AI 判讀 → 輔導卡。先讀逐字稿。")
        if self.done("get_call")[-1][2]:
            return self.reply(f"讀不到 {self.call_id}：{self.done('get_call')[-1][1].get('error')}")
        for name in ("run_scorecard", "get_sentiment"):
            if not self.done(name):
                return self.call(name, self.args())
        plan = self.planned_findings()
        tried = len(self.done("add_qa_finding"))
        if tried < len(plan):
            return self.call("add_qa_finding", self.args(**plan[tried]))
        added = [r["finding"] for _, r, err in self.done("add_qa_finding") if not err]
        failed = [r for r in self.last("run_scorecard").get("rules", []) if r["status"] == "fail"]
        confirmed = [f for f in added if f.get("rule_id") == "R-QA05"]
        if (failed or added) and not self.done("draft_coaching"):
            return self.call("draft_coaching", self.args(**self.coaching(failed, confirmed, added)))
        dc = self.last("draft_coaching")
        score = dc.get("score", self.last("run_scorecard").get("score"))
        risk = dc.get("risk") or (self.last("get_sentiment").get("risk_detail") or {}).get("level", "—")
        names = [r["rule_id"] for r in failed] + (["R-QA05"] if confirmed else [])
        text = f"{self.call_id} 品檢完成：程式分數 {score}、客訴風險 {risk}。"
        text += f"未通過 {'、'.join(names)}。" if names else "評分表全部通過。"
        if added:
            text += f"AI 判讀 {len(added)} 項（都附原句與時間）。"
        if dc:
            text += "輔導卡草稿已寫好，請主管確認後再送輔導。"
        if confirmed:
            text += "有不當推銷話術，可以按「轉法遵」。"
        return self.reply(text)

    def coaching(self, failed: list[dict], confirmed: list[dict], findings: list[dict]) -> dict:
        info = self.last("get_call").get("call", {})
        items = []
        for r in failed + ([{"rule_id": "R-QA05", "quote": confirmed[0]["quote"], "time": confirmed[0]["time"],
                             "phrase": ""}] if confirmed else []):
            problem, sugg, ex = TEMPLATES[r["rule_id"]]
            if r["rule_id"] == "R-QA03" and r.get("phrase"):
                problem = f"說了禁用語「{r['phrase']}」"
            digits = re.sub(r"\D", "", r.get("phrase") or "")[-4:] or "1234"
            ex = ex.format(name=str(info.get("agent_name", "")).replace("（虛構）", ""), emp=info.get("employee_no", ""),
                           last4=digits)
            t = r.get("time")
            items.append({"rule_id": r["rule_id"], "problem": problem, "quote": r.get("quote", ""),
                          "time": _mmss(t) if isinstance(t, (int, float)) else (t or ""), "suggestion": sugg, "example": ex})
        for f in findings:
            if f["category"] == "improper_sales" or f["category"] not in TEMPLATES:
                continue
            problem, sugg, ex = TEMPLATES[f["category"]]
            items.append({"category": f["category"], "problem": problem, "quote": f["quote"], "time": f["time_label"],
                          "suggestion": sugg, "example": ex})
        note = "這張卡只做輔導：每一項都附原句，照範例句練習一次就好。"
        return {"items": items, "note": note}

    def answer(self) -> LLMResponse:
        if not self.call_id:
            if not self.done("list_calls"):
                return self.call("list_calls", {}, "先看今天的通話清單與摘要。")
            s = self.last("list_calls").get("summary", {})
            if not s.get("scored"):
                return self.reply("今天的通話還沒品檢，請先按「批次品檢」。")
            cb = "、".join(c["call_id"] for c in s.get("callbacks", [])) or "沒有"
            top = "、".join(f"{x['rule_id']} {x['label']}（{x['count']} 通）" for x in s.get("top_issues", []))
            return self.reply(f"今天已品檢 {s['scored']} 通，平均 {s['avg_score']} 分（程式算）；常見問題：{top or '無'}；需回電：{cb}。")
        if not self.done("get_call"):
            return self.call("get_call", self.args(), f"先讀 {self.call_id} 的評分與逐字稿。")
        d = self.last("get_call")
        rules, findings = d.get("rules", []), d.get("findings", [])
        if not rules:
            return self.reply(f"{self.call_id} 還沒品檢，請先按「批次品檢」。")
        want = "R-QA05" if ("推銷" in self.question or "R-QA05" in self.question) else None
        lines = []
        for r in rules:
            if r["status"] in ("fail", "suspect") and (want is None or r["rule_id"] == want):
                lines.append(f"- {r['rule_id']} {r['label']}（{r['time_label']}「{r['quote']}」）：{r['message']}")
        for f in findings:
            if want is None or f.get("rule_id") == want or f["category"] == "improper_sales":
                lines.append(f"- AI 判讀 {f['finding_id']}（{f['time_label']}「{f['quote']}」）：{f['message']}")
        if not lines:
            return self.reply(f"{self.call_id} 這部分沒有問題：評分表通過，分數 {d['call'].get('score')}（程式算）。")
        head = (f"{self.call_id} 算不當推銷的依據：程式先找到推銷關鍵詞（R-QA05 觸發），AI 判讀確認原句，才扣分。"
                if want else f"{self.call_id} 的扣分與發現（分數 {d['call'].get('score')}，程式算）：")
        return self.reply(head + "\n" + "\n".join(lines))


def complete(system: str, messages, tools) -> LLMResponse:
    return Script(system, messages, tools).next()


__all__ = ["complete"]
