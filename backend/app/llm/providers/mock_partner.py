"""客戶端（AI 金融夥伴，app.partner）的離線劇本：用關鍵字決定工具。能跑完整條 demo 主線；render_panel 依步驟回固定 spec。

照抄自組員 sme-loan-agent 的 backend/app/llm/providers/mock_provider.py（來源見 data/partner/SOURCE.md）。
客戶端在 mock 模式直接用 PartnerMockProvider（app/partner/llm/gateway.py）；本 repo 的 MockProvider 收到
客戶端的工具（save_fields／focus_field）時也分派到 complete()。
"""
from __future__ import annotations

import itertools
import json
import re

from ..types import LLMResponse, Message, ToolCall, ToolSpec

_ids = itertools.count(1)
FALLBACK = "查無相關資料，請預約行員回電。"
PURPOSE = [("green", "太陽能|節能|減碳|綠能"), ("startup", "創業|開店|開辦|剛開"), ("capex", "設備|機器|機台|廠房|裝修"),
           ("working_capital", "買料|購料|備料|料款|木料|原料|發薪|薪水|備貨|進貨|週轉|周轉|買木")]
IND = [("家具製造", "家具|木作|木工"), ("餐飲", "餐飲|餐廳|咖啡|小吃"), ("物流運輸", "物流|貨運"), ("食品製造", "食品|烘焙"), ("農產品批發", "農產|蔬果"),
       ("金屬製品製造", "五金|金屬"), ("文創設計", "設計|文創"), ("旅宿業", "旅宿|民宿|旅館"), ("室內裝修", "室內裝修|裝潢公司"), ("醫療服務", "診所|牙醫")]
PANELS = {
    "terms": {"panel_id": "terms", "title": "金額與期間", "components": [{"type": "slider", "id": "amount", "bind": "case.requested_amount"},
                                                                 {"type": "slider", "id": "months", "bind": "case.tenor_months"}, {"type": "calc_card", "id": "calc"}]},
    "plans": {"panel_id": "plans", "title": "推薦方案", "components": [{"type": "product_cards", "id": "cards"}]},
    "D01": {"panel_id": "form-D01", "title": "授信申請書", "components": [{"type": "doc_preview", "id": "D01", "props": {"code": "D01"}}]},
    "D09": {"panel_id": "form-D09", "title": "信用保證申請書", "components": [{"type": "doc_preview", "id": "D09", "props": {"code": "D09"}}]},
}


def extract(text: str) -> dict:
    from ...partner.modules.sme_loan.service import cn, parse_amount
    a: dict = {}
    other = re.match(r"\s*其他[：:]\s*(.+)", text)
    if other:  # 選「其他」自行輸入的用途
        a |= {"purpose": "other", "purpose_note": other.group(1).strip()}
    for k, pat in ([] if other else PURPOSE):
        if re.search(pat, text):
            a["purpose"] = k
            break
    amt = parse_amount(text)
    if amt:
        a["amount"] = amt
    for k, pat in IND:
        if re.search(pat, text):
            a["industry"] = k
            break
    m = re.search(r"(?:成立|設立|開了|做了|經營|營運)\D{0,3}(\d{1,2}|[一二兩三四五六七八九十]+)\s*年", text)
    if m:
        a["years"] = int(m.group(1)) if m.group(1).isdigit() else cn(m.group(1))
    if re.search(r"(沒有?|無)[^，。？?]{0,6}(擔保|抵押|房|土地|定存)", text):
        a["collateral"] = False
    elif re.search(r"(有|提供)[^，。？?]{0,6}(擔保|抵押|房|土地|定存)", text) and not re.search(r"有沒有|[？?嗎]", text):
        a["collateral"] = True
    return a


def pick(text: str, stage: str) -> tuple[str, dict] | None:
    from ...partner.modules.sme_loan.service import parse_amount
    code = re.search(r"SME-\d{2}", text, re.I)
    months = re.search(r"(\d{1,3})\s*(?:個月|期)", text)
    if re.search(r"真人|行員.*(電話|聯絡|談|講|問)|找行員|專員|打給我|回電|客服", text):
        return "book_callback", {}
    if stage == "諮詢" and re.match(r"\s*其他[：:]\s*\S", text):
        return "save_fields", extract(text)
    ask = bool(re.search(r"[？?]|什麼|怎麼|怎樣|為什麼|為何|如何|哪裡|哪一|是誰|多久|嗎|呢", text))
    if re.search(r"(幫我|我要|直接)?(送出|送件)", text) and not ask:
        return "submit_application", {}
    if stage != "諮詢" and (parse_amount(text) or months) and re.search(r"改|調|降|換|拉", text):
        return "set_terms", {**({"amount": parse_amount(text)} if parse_amount(text) else {}), **({"months": int(months.group(1))} if months else {})}
    if re.search(r"(月付|每月|每個月|一個月).*(多少|還|為何)|要還多少|試算|總共.*(利息|成本)|利息.*多少|手續費.*多少|如果借|借.*要還", text):
        a = {"code": code.group()} if code else {}
        if parse_amount(text):
            a["amount"] = parse_amount(text)
        if months:
            a["months"] = int(months.group(1))
        return "estimate", a
    if re.search(r"(看|打開|開|給我).*(申請書|申請表)", text):
        return "render_panel", {"spec": PANELS["D09" if "信保" in text or "保證" in text else "D01"]}
    if re.search(r"(看|打開|回到|顯示).*(滑桿|金額|期數|期間|試算)", text):
        return "render_panel", {"spec": PANELS["terms"]}
    if re.search(r"(看|打開|回到|換|比較|其他|推薦).*方案", text):
        return "render_panel", {"spec": PANELS["plans"]}
    if code:
        return "get_product", {"code": code.group()}
    if stage == "諮詢" and not ask:
        a = extract(text)
        if a:
            return "save_fields", a
    if re.search(r"應備文件|待補文件|缺什麼|還缺|要準備什麼|哪些文件|什麼文件|文件清單", text):
        return "list_documents", {}
    if re.search(r"體檢|徵信|評估|待確認|會問什麼|扣分|哪裡不好|問題在哪", text):
        return "health_check", {}
    if re.search(r"進度|目前狀態|到哪|下一步|接下來|現在要做什麼", text):
        return "status", {}
    if stage == "諮詢":
        a = extract(text)
        if a and not ask:
            return "save_fields", a
    return "focus_field", {"question": text}


class PartnerMockProvider:
    name = "mock"
    model = "mock-partner-v1"

    def complete(self, system: str, messages: list[Message], tools: list[ToolSpec]) -> LLMResponse:
        if any(t.name == "interpret_finance_chat" for t in tools):
            from ...partner.modules.personal_finance.chat import NAME, mock_interpret

            data = json.loads(messages[-1]["content"][0]["text"])
            call = ToolCall(id=f"mock-{next(_ids)}", name=NAME, input=mock_interpret(data))
            block = {"type": "tool_use", "id": call.id, "name": call.name, "input": call.input}
            return LLMResponse(content=[block], text="", tool_calls=[call], stop_reason="tool_use",
                               provider=self.name, model=self.model)
        if any(t.name == "organize_personal_ledger" for t in tools):
            from ...partner.modules.personal_finance.agent import NAME, mock_review

            data = json.loads(messages[-1]["content"][0]["text"])
            result = mock_review(data)
            call = ToolCall(id=f"mock-{next(_ids)}", name=NAME, input=result)
            block = {"type": "tool_use", "id": call.id, "name": call.name, "input": result}
            return LLMResponse(content=[block], text="", tool_calls=[call], stop_reason="tool_use",
                               provider=self.name, model=self.model)
        if any(t.name == "collect_personal_fields" for t in tools):
            from ...partner.modules.personal_loan.agent import mock_intent
            data = json.loads(messages[-1]["content"][0]["text"])
            call = ToolCall(id=f"mock-{next(_ids)}", name="collect_personal_fields",
                            input=mock_intent(data["text"], data.get("awaiting")))
            block = {"type": "tool_use", "id": call.id, "name": call.name, "input": call.input}
            return LLMResponse(content=[block], text="", tool_calls=[call], stop_reason="tool_use",
                               provider=self.name, model=self.model)
        if "【企業開戶模組】" in system:  # 企業開戶的劇本在模組自己的資料夾
            from ...partner.modules.biz_account import mock as biz_account_mock
            return biz_account_mock.complete(system, messages, tools)
        if "【薪資轉帳模組】" in system:
            from ...partner.modules.payroll import mock as payroll_mock
            return payroll_mock.complete(system, messages, tools)
        if "【進口開狀模組】" in system:
            from ...partner.modules.trade_lc import mock as trade_lc_mock
            return trade_lc_mock.complete(system, messages, tools)
        last = messages[-1]["content"]
        results = [b for b in last if b.get("type") == "tool_result"]
        if results:
            says = [json.loads(b["content"]).get("say", "") for b in results]
            return self._text("\n".join(s for s in says if s) or FALLBACK)
        text = next((b["text"] for b in reversed(last) if b.get("type") == "text"), "")
        lines = text.splitlines()
        stage = re.search(r'"階段": "(\w+)"', system)
        hit = pick(lines[-1] if lines else "", stage.group(1) if stage else "諮詢") if tools else None
        if not hit:
            return self._text(FALLBACK)
        call = ToolCall(id=f"mock-{next(_ids)}", name=hit[0], input=hit[1])
        return LLMResponse(content=[{"type": "tool_use", "id": call.id, "name": call.name, "input": call.input}], text="", tool_calls=[call],
                           stop_reason="tool_use", provider="mock", model="mock-partner-v1")

    def _text(self, t: str) -> LLMResponse:
        return LLMResponse(content=[{"type": "text", "text": t}], text=t, provider="mock", model="mock-partner-v1")


TOOL_NAMES = ("save_fields", "focus_field")  # 客戶端專屬工具名；本 repo MockProvider 依此分派


def is_partner(tools: list[ToolSpec]) -> bool:
    return any(t.name in TOOL_NAMES for t in tools)


def complete(system: str, messages: list[Message], tools: list[ToolSpec]) -> LLMResponse:
    return PartnerMockProvider().complete(system, messages, tools)
