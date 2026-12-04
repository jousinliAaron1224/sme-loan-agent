"""進口開狀的離線劇本（mock）。"""
from __future__ import annotations

import itertools
import json
import re

from ...llm.types import LLMResponse, ToolCall
from . import service

_ids = itertools.count(1)
ASK = re.compile(r"[？?]|什麼|為何|為什麼|如何|怎麼|嗎|要不要|需不需要|多久")
COUNTRY = r"越南|泰國|印尼|馬來西亞|日本|韓國|中國|美國|德國|義大利|印度|菲律賓|澳洲|加拿大"
CUR = {"美金": "USD", "美元": "USD", "USD": "USD", "歐元": "EUR", "EUR": "EUR", "日圓": "JPY", "日幣": "JPY", "JPY": "JPY", "人民幣": "CNY", "CNY": "CNY",
       "港幣": "HKD", "港元": "HKD", "英鎊": "GBP", "澳幣": "AUD", "澳元": "AUD", "加拿大幣": "CAD", "加幣": "CAD", "加元": "CAD", "新加坡幣": "SGD", "新幣": "SGD", "瑞士法郎": "CHF", "瑞郎": "CHF", "紐西蘭幣": "NZD", "紐幣": "NZD", "泰銖": "THB", "南非幣": "ZAR", "瑞典克朗": "SEK", "韓元": "KRW", "韓幣": "KRW", "越南盾": "VND", "令吉": "MYR", "披索": "PHP", "印尼盾": "IDR", "HKD": "HKD", "GBP": "GBP", "AUD": "AUD", "CAD": "CAD", "SGD": "SGD", "CHF": "CHF", "NZD": "NZD", "THB": "THB", "ZAR": "ZAR", "SEK": "SEK", "KRW": "KRW", "VND": "VND", "MYR": "MYR", "PHP": "PHP", "IDR": "IDR"}
DATE = r"(\d{4}\s*[-/年.]\s*\d{1,2}\s*[-/月.]\s*\d{1,2}\s*日?|\d{1,2}\s*月\s*\d{1,2}\s*日)"


def extract(text: str, asking: str) -> dict:
    t = text.strip().rstrip("。")
    v: dict = {}
    m = re.search(r"進口(?:一批)?([一-鿿]{2,10}?)(?:[，,。]|$|，對方|對方)", t)
    if m:
        v["goods"] = m.group(1)
    elif asking == "goods":
        v["goods"] = re.sub(r"^(是|為|貨品是|進口)", "", t)
    m = re.search(COUNTRY, t)
    if m:
        v["beneficiary_country"] = m.group(0)
    m = re.search(r"([A-Z][A-Z0-9&.,'\- ]{2,}?(?:CO\.,? ?LTD\.?|LTD\.?|INC\.?|CORP\.?|LIMITED|CO\.))", t.upper()) if re.search(r"[A-Za-z]{3}", t) else None
    if m:
        v["applicant_name" if asking in ("applicant_name", "applicant_tax") else "beneficiary_name"] = m.group(1).strip()
    m = re.search(r"(?<!\d)(\d{8})(?!\d)", t)
    if m and not re.search(DATE, t):
        v["applicant_tax"] = m.group(1)
    for w, c in CUR.items():
        if w in t.upper() if w.isascii() else w in t:
            v["currency"] = c
            break
    m = re.search(r"(\d[\d,]*(?:\.\d+)?)\s*(萬)?", re.sub(DATE, "", t))
    if m and ("currency" in v or asking in ("currency", "amount")) and not re.search(r"天", t):
        n = float(m.group(1).replace(",", "")) * (10000 if m.group(2) else 1)
        if n >= 100:
            v["amount"] = n
    if re.search(r"約|左右|上下", t) and "amount" in v:
        v["tolerance"] = "約（±10%）"
    m = re.search(r"\b(FOB|CFR|CIF|FCA|CPT|CIP)\b\s*([一-鿿]{2,4})?", t.upper() if t.isascii() else t, re.I)
    if m:
        v["incoterm"] = m.group(1).upper()
        if m.group(2):
            v["to_port"] = m.group(2)
    if re.search(r"海運|船", t):
        v["transport"] = "海運"
    elif re.search(r"空運|飛機", t):
        v["transport"] = "空運"
    if re.search(r"即期", t):
        v["tenor"] = "即期"
    m = re.search(r"遠期\s*(\d+)\s*天|(\d+)\s*天(?:後)?付款", t)
    if m:
        v["tenor"], v["tenor_days"] = "遠期", int(m.group(1) or m.group(2))
    dates = re.findall(DATE, t)
    for d in dates:
        pass
    m = re.search(r"(?:最後裝運|裝運)[日期]*\s*(?:是|為)?\s*" + DATE, t)
    if m:
        v["latest_ship"] = m.group(1)
    m = re.search(r"(?:有效期限|效期|有效日)\s*(?:是|為)?\s*" + DATE, t)
    if m:
        v["expiry"] = m.group(1)
    if dates and asking in ("latest_ship", "expiry") and asking not in v:
        v[asking] = dates[0]
    m = re.search(r"提示期間\s*(\d+)\s*天", t)
    if m:
        v["presentation"] = int(m.group(1))
    m = re.search(r"SWIFT\s*(?:代碼|碼)?\s*(?:是|為)?\s*([A-Za-z0-9]{6,12})", t, re.I)
    if m:
        v["advising_swift"] = m.group(1).upper()
    if re.search(r"已.*額度|有額度|核有", t) and not re.search(r"沒有|尚未|還沒", t):
        v["has_limit"] = "已核有"
    elif re.search(r"(沒有|尚未|還沒).*額度", t):
        v["has_limit"] = "尚未核有"
    if asking == "to_port" and not v:
        v["to_port"] = t
    opts = service.FIELDS.get(asking, (None, None, None))[2]
    if opts and t in opts:
        v[asking] = t
    return v


def pick(text: str) -> tuple[str, dict]:
    from ... import state
    at = state.get()["at"]
    miss = service.missing(at) if at else []
    asking = miss[0] if miss else ""
    if re.search(r"真人|回電|找行員|專員", text):
        return "book_callback", {}
    if ASK.search(text):
        if re.search(r"一致|檢核|條件.*(對|問題)", text):
            return "check_terms", {}
        if re.search(r"進度|到哪|下一步", text):
            return "status", {}
        return "answer_question", {"question": text}
    v = extract(text, asking)
    if v:
        return "save_answer", {"values": v}
    return "status", {}


def complete(system: str, messages: list, tools: list) -> LLMResponse:
    last = messages[-1]["content"]
    results = [b for b in last if b.get("type") == "tool_result"]
    if results:
        says = [json.loads(b["content"]).get("say", "") for b in results]
        t = "\n".join(s for s in says if s) or "查無相關資料，請預約行員回電。"
        return LLMResponse(content=[{"type": "text", "text": t}], text=t, provider="mock", model="mock-trade-lc")
    text = next((b["text"] for b in reversed(last) if b.get("type") == "text"), "")
    lines = text.splitlines()
    name, args = pick(lines[-1] if lines else "")
    call = ToolCall(id=f"mock-lc-{next(_ids)}", name=name, input=args)
    return LLMResponse(content=[{"type": "tool_use", "id": call.id, "name": name, "input": args}], text="", tool_calls=[call],
                       stop_reason="tool_use", provider="mock", model="mock-trade-lc")
