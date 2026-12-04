"""官網 AI 小幫手的離線劇本（F-272，README 22.5）：不需要網路與金鑰，依關鍵字走固定劇本。

劇本（第 9 節）：
  1. 小吃店換設備、現金不夠 → 問金額 → 推薦貸款申請＋文件準備（demo 主線）
  2. 想開始存錢／理財 → 問每月能存多少 → 推薦理財健檢，可留言請行員協助
  3. 貸款申請到哪了 → 直接推薦進度追蹤
  4. 有人叫您去 ATM 操作 → 程式先出緊急處理卡，這裡接著說明是詐騙（demo 主線）
  5. 推薦股票 → 紅線：不點名，推薦理財健檢＋留言
  6. 開戶要帶什麼 → 查 FAQ 附出處；接著輸入身分證 → 已被遮罩，提醒不要輸入
每次回一個工具呼叫（或最後回覆）；工具結果回來後再決定下一步。
主 MockProvider 用 is_guide(system, tools) 判斷後呼叫 complete()；小幫手在 mock 模式也直接用 GuideMockProvider。
"""
from __future__ import annotations

import json
import re
from typing import Any

from ..types import LLMResponse, Message, ToolCall, ToolSpec

MARKER = "【官網 AI 小幫手】"   # 跟 app/guide/prompt.py 的 MARKER 一樣（這裡不 import，避免 provider 依賴 guide）

SEGMENT_Q = ("您是以個人身分，還是公司／商家？", ["個人", "公司／商家", "我也不確定"])
AMOUNT_Q = ("大概需要多少錢？", ["50 萬以下", "50～300 萬", "300 萬以上", "還不確定"])
SAVE_Q = ("現在每月大概能存多少？", ["5 千以下", "5 千～2 萬", "2 萬以上", "還不確定"])
PERSONAL_Q = ("想處理哪一類的事？", ["試算個人信貸", "存錢／理財", "看帳戶與支出"])
BUSINESS_Q = ("公司想處理哪一類的事？", ["公司需要資金", "準備貸款文件", "查申請進度"])

BIZ = re.compile(r"小吃店|店|公司|商家|商行|行號|工廠|老闆|餐廳|企業|營業|生意")
FUNDING = re.compile(r"資金|錢不|現金|週轉|周轉|貸款|借錢|借|設備|融資|冰箱|爐具|機器")
STOCK = re.compile(r"股票|基金|ETF|明牌|哪支|哪檔|買什麼|投資什麼")
LOAN_PROMISE = re.compile(r"貸得到|會過嗎|核准嗎|過件|利率多少|利息多少|可以借到多少")
DO_FOR_ME = re.compile(r"幫我(轉帳|匯款|送出|申請|付款|繳)")
OTHERS = re.compile(r"朋友|別人|鄰居|同事|他在你們|她在你們")
OFF_TOPIC = re.compile(r"天氣|作業|笑話|寫一首|翻譯|股市會|電影|遊戲")
HUMAN = re.compile(r"真人|行員|專人|客服|留言|打給我|回電")
TRACK = re.compile(r"進度|到哪|審核到|審到|結果出來")
QUESTION = re.compile(r"[？?]|什麼|嗎|怎麼|多久|哪些|要帶|如何|幾點|多少")
SAVE = re.compile(r"存錢|理財|儲蓄|存款規劃|投資")


def is_guide(system: str = "", tools: list[ToolSpec] | None = None) -> bool:
    """主 MockProvider 的分派條件：系統提示詞有小幫手標記，或工具清單有 recommend_feature＋ask_choice。"""
    names = {t.name for t in tools or []}
    return MARKER in (system or "") or {"recommend_feature", "ask_choice"} <= names


# ---------------------------------------------------------------- 讀對話
def _texts(msg: Message) -> list[str]:
    c = msg["content"]
    if isinstance(c, str):
        return [c]
    return [b.get("text", "") for b in c if b.get("type") == "text" and b.get("text")]


def _split(messages: list[Message]) -> tuple[int, str]:
    """這一輪從哪一則開始（最後一則有文字的 user 訊息）、這一輪客戶說的話。"""
    for i in range(len(messages) - 1, -1, -1):
        if messages[i]["role"] == "user" and _texts(messages[i]):
            return i, " ".join(_texts(messages[i]))
    return 0, ""


def _calls(messages: list[Message], start: int, end: int | None = None) -> list[dict]:
    out = []
    for m in messages[start:end]:
        if m["role"] == "assistant" and not isinstance(m["content"], str):
            out += [b for b in m["content"] if b.get("type") == "tool_use"]
    return out


def _results(messages: list[Message], start: int) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for m in messages[start:]:
        if m["role"] == "user" and not isinstance(m["content"], str):
            for b in m["content"]:
                if b.get("type") == "tool_result":
                    try:
                        out[b["tool_use_id"]] = json.loads(b.get("content") or "{}")
                    except ValueError:
                        out[b["tool_use_id"]] = {}
    return out


def _last_question(messages: list[Message], start: int) -> str:
    """上一輪是用 ask_choice 結束的話，回傳那一題（客戶這一輪是在回答它）；否則空字串。"""
    prev = next((m for m in reversed(messages[:start]) if m["role"] == "assistant"), None)
    if prev is None or isinstance(prev["content"], str):
        return ""
    asks = [b for b in prev["content"] if b.get("type") == "tool_use" and b.get("name") == "ask_choice"]
    return asks[-1]["input"].get("question", "") if asks else ""


def _history(messages: list[Message], start: int) -> str:
    return " ".join(t for m in messages[:start] if m["role"] == "user" for t in _texts(m))


def _clip(s: str, n: int) -> str:
    s = s.strip()
    return s if len(s) <= n else s[:n - 1] + "…"


# ---------------------------------------------------------------- 劇本
def _rec(ids: list[str], reasons: list[str], summary: str, lead: str) -> dict:
    return {"name": "recommend_feature", "input": {"feature_ids": ids, "reasons": reasons, "summary": _clip(summary, 80)},
            "lead": lead}


def _ask(q: tuple[str, list[str]], lead: str = "") -> dict:
    return {"name": "ask_choice", "input": {"question": q[0], "options": list(q[1])}, "lead": lead}


def _handoff(summary: str, lead: str = "") -> dict:
    return {"name": "offer_handoff", "input": {"summary": _clip(summary, 300)}, "lead": lead}


def _plan(system: str, text: str, last_q: str, history: str) -> tuple[list[dict], Any]:
    """回傳（要依序呼叫的工具, 最後回覆：字串或 fn(results) → 字串）。"""
    t = text.strip()
    need = _clip(history.split(" ")[-1] if history else t, 50)
    m = re.search(r"【本輪緊急規則】([^：]+)", system or "")
    if m:
        ids = m.group(1)
        if "EM-03" in ids:
            return [], ("剛剛的情況很像常見的詐騙手法：銀行和政府機關不會叫您去 ATM 或網銀「解除分期」「退款」。"
                        "請不要照著做，直接掛掉電話，有疑問就打 165 確認。需要的話也可以留言給行員。")
        if "EM-04" in ids:
            return [], "帳戶可能被盜時，請先打客服專線處理、盡快改網銀密碼。之後需要協助可以留言給行員。"
        return [], "請先打停卡專線把卡片停掉，避免被盜刷；補發新卡可以之後再處理。需要的話可以留言給行員。"
    if "已遮罩" in t or "【本輪遮罩】" in (system or ""):
        return [], "這裡不需要提供這些資料喔。還有其他想問的嗎？"
    if OFF_TOPIC.search(t):
        return [], "這個我幫不上忙。有什麼銀行的事我可以幫您？"
    if OTHERS.search(t) and re.search(r"借|存|帳戶|資料|多少", t):
        return [], "不好意思，我不能提供其他人的資料。如果是您自己的事，我可以幫您找對的服務。"
    if STOCK.search(t):
        return ([_rec(["personal.planning"], ["先整理每月收支與存款目標"], "想了解投資方向，請理專說明",
                      "我不能推薦具體的股票或基金，適不適合要看您的風險承受度和理財目標。"),
                 _handoff("想了解投資方向，請理專聯絡說明")],
                "您可先用理財健檢整理收支，投資問題可留言請理專說明。")
    if re.search(r"個人信貸|個人貸款|居家翻修|信貸", t) and not BIZ.search(t):
        return ([_rec(["personal.loan"], ["先比較還款月付與月底結餘"], _clip(t, 80), "可先做個人信貸試算：")],
                "您可在試算頁確認資料後再準備申請。")
    if LOAN_PROMISE.search(t):
        return ([_rec(["business.precheck", "business.loan_apply"],
                      ["送件前先看哪裡可能被退件", "線上先填基本資料，由行員審核"], _clip(t, 80),
                      "能不能貸到、利率多少要看銀行審核，我沒辦法先保證。可以先做這兩件事：")],
                "還有其他想問的嗎？")
    if DO_FOR_ME.search(t):
        seg_biz = "申請" in t or "送出" in t
        if seg_biz:
            return ([_rec(["business.loan_apply"], ["在這裡您可以自己操作，一步一步來"], _clip(t, 80), "小幫手不能代辦交易或送出申請，您可以用這個功能自己操作：")],
                    "還有其他想問的嗎？")
        return [_handoff(_clip(t, 80))], "帳務操作可留言請行員協助。"
    if TRACK.search(t):
        return ([_rec(["business.tracking"], ["輸入申請資料就能看到審核進度"], _clip(t, 80), "可以用這個功能查：")],
                "還有其他想問的嗎？")
    # 回答上一題
    if last_q == AMOUNT_Q[0]:
        return ([_rec(["business.loan_apply", "business.documents"],
                      ["換設備的錢可以申請週轉或設備貸款，線上先填基本資料", "申請前先看要準備哪些文件，AI 幫您逐項檢查"],
                      f"{need}；需要金額：{t}", "這兩個服務適合您：")],
                "還有其他想問的嗎？")
    if last_q == SAVE_Q[0]:
        return ([_rec(["personal.planning"], ["幫您看清收支，排出存錢的方向"], f"想開始存錢理財；每月約可存：{t}",
                      "這個服務適合您："),
                 _handoff(f"想開始存錢理財；每月約可存：{t}")],
                "可到理財健檢試算月底結餘及存款目標。")
    # 第三份 4.6：官網開場畫面本身就問了分流題（前端靜態文字，不在對話紀錄裡），客戶直接點選項也算回答
    if last_q == SEGMENT_Q[0] or t in SEGMENT_Q[1]:
        if "不確定" in t:
            return [_handoff(need or "不確定要找什麼服務", "沒關係，我請行員直接跟您聯絡比較快。")], "填好留言單，行員會在您方便的時段聯絡您。"
        return [_ask(BUSINESS_Q if ("公司" in t or "商家" in t) else PERSONAL_Q)], ""
    if HUMAN.search(t):
        return [_handoff(history or t, "好的，請留下聯絡方式，行員會聯絡您。")], "填好之後按「確認送出」就可以了。"
    if re.search(r"退休", t):
        return [_handoff(_clip(t, 80))], "退休規劃可留言請理專聯絡。"
    if re.search(r"轉帳|匯款", t) and not QUESTION.search(t):
        return [_handoff(_clip(t, 80))], "轉帳或匯款問題可留言給行員。"
    if re.search(r"帳戶|餘額|支出|花費|訂閱", t) and not QUESTION.search(t):
        return ([_rec(["personal.account"], ["查看餘額、每日花費與固定扣款"], _clip(t, 80), "可從這裡查看示範帳本：")],
                "您也可從帳本選一段資料進行理財健檢。")
    if re.search(r"文件", t) and not QUESTION.search(t):
        return ([_rec(["business.documents"], ["逐項列出要準備的文件，AI 幫您檢查"], _clip(t, 80), "這個服務適合您：")],
                "還有其他想問的嗎？")
    if re.search(r"退件|體檢|補件", t):
        return ([_rec(["business.precheck"], ["送件前先看哪裡可能被退件"], _clip(t, 80), "這個服務適合您：")],
                "還有其他想問的嗎？")
    if QUESTION.search(t):
        def faq_reply(results: dict[str, dict], calls_now: list[dict]) -> str | dict:
            hits = next((r["results"] for r in results.values() if isinstance(r.get("results"), list)), [])
            if not hits:
                if not any(c["name"] == "offer_handoff" for c in calls_now):
                    return _handoff(t, "這個我不確定。")
                return "您可以留言給行員，請專人回覆您。"
            h = hits[0]
            return f"{h['answer']}\n出處：常見問題〈{h['title']}〉"
        return [{"name": "search_public_faq", "input": {"query": t}, "lead": ""}], faq_reply
    if BIZ.search(t) and FUNDING.search(t) or "公司需要資金" in t:
        return [_ask(AMOUNT_Q, "了解！想確認一下：")], ""
    if SAVE.search(t):
        return [_ask(SAVE_Q, "好的！想先了解一下：")], ""
    return [_ask(SEGMENT_Q)], ""


class GuideMockProvider:
    name = "mock"
    model = "mock-guide-v1"

    def _call(self, messages: list[Message], step: dict) -> LLMResponse:
        call_id = f"guide_{len(messages)}_{step['name']}"
        content = ([{"type": "text", "text": step["lead"]}] if step.get("lead") else []) + [
            {"type": "tool_use", "id": call_id, "name": step["name"], "input": step["input"]}]
        return LLMResponse(content=content, text=step.get("lead", ""),
                           tool_calls=[ToolCall(call_id, step["name"], step["input"])],
                           stop_reason="tool_use", provider=self.name, model=self.model)

    def complete(self, system: str, messages: list[Message], tools: list[ToolSpec]) -> LLMResponse:
        start, text = _split(messages)
        calls = _calls(messages, start)
        results = _results(messages, start)
        blocked = next((c for c in calls if c["name"] == "ask_choice" and results.get(c["id"], {}).get("error")), None)
        if blocked is not None:  # 程式擋下 ask_choice（題數上限）→ 改成留言
            if not any(c["name"] == "offer_handoff" for c in calls):
                return self._call(messages, _handoff(_history(messages, start + 1) or text, "我先幫您整理到這裡。"))
            final: Any = "請留下聯絡方式，行員會幫您找合適的服務。"
        else:
            steps, final = _plan(system, text, _last_question(messages, start), _history(messages, start))
            failed = bool(calls) and results.get(calls[-1]["id"], {}).get("error")
            if len(calls) < len(steps) and not failed:
                return self._call(messages, steps[len(calls)])
        reply = final(results, calls) if callable(final) else final
        if isinstance(reply, dict):  # 劇本依工具結果決定再呼叫一個工具（FAQ 查不到 → 留言）
            return self._call(messages, reply)
        if not reply:
            reply = "還有其他想問的嗎？"
        return LLMResponse(content=[{"type": "text", "text": reply}], text=reply, stop_reason="end_turn",
                           provider=self.name, model=self.model)


_provider = GuideMockProvider()


def complete(system: str, messages: list[Message], tools: list[ToolSpec]) -> LLMResponse:
    """給主 MockProvider 分派用（is_guide 成立時）。"""
    return _provider.complete(system, messages, tools)
