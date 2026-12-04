"""離線 provider：用關鍵字決定工具，用工具的 say 當回覆。能跑完整條 demo 主線。"""
from __future__ import annotations

import itertools
import json
import re

from ..types import LLMResponse, Message, ToolCall, ToolSpec

_ids = itertools.count(1)
FALLBACK = "這個我查不到，按「找真人行員」，由行員回覆你。"
PURPOSE = [("green", "太陽能|節能|減碳|綠能"), ("startup", "創業|開店|開辦|剛開"),
           ("capex", "設備|機器|機台|廠房|裝修"), ("working_capital", "買料|備料|木料|原料|發薪|薪水|備貨|進貨|週轉|周轉|買木")]
IND = [("家具製造", "家具|木作|木工"), ("餐飲", "餐飲|餐廳|咖啡|小吃"), ("物流運輸", "物流|貨運"), ("食品製造", "食品|烘焙"),
       ("農產品批發", "農產|蔬果"), ("金屬製品製造", "五金|金屬"), ("文創設計", "設計|文創"), ("旅宿業", "旅宿|民宿|旅館"),
       ("室內裝修", "室內裝修|裝潢公司"), ("醫療服務", "診所|牙醫")]


def extract(text: str) -> dict:
    from ...service import _cn, parse_amount
    a: dict = {}
    for k, pat in PURPOSE:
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
    m = re.search(r"(?:成立|開了|做了|經營)\D{0,3}(\d{1,2}|[一二兩三四五六七八九十]+)\s*年", text) or re.fullmatch(r"\s*(\d{1,2})\s*年\s*", text)
    if m:
        a["years"] = int(m.group(1)) if m.group(1).isdigit() else _cn(m.group(1))
    if re.search(r"(沒有?|無)[^，。]{0,6}(擔保|抵押|房|土地|定存)", text):
        a["collateral"] = False
    elif re.search(r"(有|提供)[^，。]{0,6}(擔保|抵押|房|土地|定存|廠房可)", text):
        a["collateral"] = True
    return a


def pick(text: str, role: str, consulting: bool) -> tuple[str, dict] | None:
    code = re.search(r"SME-\d{2}", text, re.I)
    if role == "rm":
        if re.search(r"退回|補件|請他補|要他補", text):
            codes = [c.upper() for c in re.findall(r"[DS]\d{2}", text, re.I)]
            for pat, c in (("401|營業稅", "D05"), ("他行存摺|別家存摺|存摺", "S01"), ("應收", "S02"), ("訂單|合約", "S03"), ("延遲|繳款", "S06"),
                           ("差異|對不起來", "S05")):
                if re.search(pat, text) and c not in codes:
                    codes.append(c)
            return "request_supplement", {"codes": codes}
        if re.search(r"送審", text) and not re.search(r"條件|規定|內規", text):
            return "send_to_review", {}
        if re.search(r"報告", text) and not re.search(r"規定|內規|查核", text):
            return "draft_credit_report", {}
        if re.search(r"待確認|要問|疑點|問題|風險|差異", text) and not re.search(r"規定|內規|怎麼處理", text):
            return "list_open_questions", {}
        if code:
            return "get_product", {"code": code.group().upper()}
        if re.search(r"進度|階段", text):
            return "get_case_status", {}
        if re.search(r"缺什麼|缺件|文件齊|文件狀態", text):
            return "build_document_checklist", {}
        return "search_policy", {"query": text}
    if re.search(r"真人|行員|專員|打電話|客服", text):
        return "handoff_to_human", {}
    if re.search(r"送出|送件|幫我送", text):
        return "submit_for_review", {}
    if re.search(r"月付|每月|每個月|手續費|利息|成本|試算|要還多少|信保", text):
        args = {"code": code.group().upper()} if code else {}
        from ...service import parse_amount
        if parse_amount(text):
            args["amount"] = parse_amount(text)
        m = re.search(r"(\d{1,3})\s*(?:個月|期)", text)
        if m:
            args["months"] = int(m.group(1))
        return "estimate_guarantee_cost", args
    if code:
        return "get_product", {"code": code.group().upper()}
    if re.search(r"進度|到哪|待辦|補什麼|要補", text):
        return "get_case_status", {}
    if re.search(r"體檢|扣分|會問什麼|檢查|哪裡不好", text):
        return "run_health_check", {}
    if re.search(r"文件|資料|準備什麼|缺什麼|還缺", text):
        return "build_document_checklist", {}
    if consulting:
        a = extract(text)
        if a:
            return "save_answers", a
    if re.search(r"方案|適合|推薦|借哪", text):
        return "recommend_products", {}
    return None


class MockProvider:
    name = "mock"
    model = "mock"

    def complete(self, system: str, messages: list[Message], tools: list[ToolSpec]) -> LLMResponse:
        last = messages[-1]["content"]
        results = [b for b in last if b.get("type") == "tool_result"]
        if results:
            says = [json.loads(b["content"]).get("say", "") for b in results]
            return self._text("\n".join(s for s in says if s) or FALLBACK)
        text = next((b["text"] for b in reversed(last) if b.get("type") == "text"), "").splitlines()[-1:]
        text = text[0] if text else ""
        names = {t.name for t in tools}
        role = "rm" if "send_to_review" in names else "customer"
        hit = pick(text, role, '"階段": "諮詢"' in system) if names else None
        if not hit:
            return self._text(FALLBACK)
        call = ToolCall(id=f"mock-{next(_ids)}", name=hit[0], input=hit[1])
        return LLMResponse(content=[{"type": "tool_use", "id": call.id, "name": call.name, "input": call.input}], text="",
                           tool_calls=[call], stop_reason="tool_use", provider="mock", model="mock")

    def _text(self, t: str) -> LLMResponse:
        return LLMResponse(content=[{"type": "text", "text": t}], text=t, provider="mock", model="mock")
