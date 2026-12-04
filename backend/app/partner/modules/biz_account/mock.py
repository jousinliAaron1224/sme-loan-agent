"""企業開戶的離線劇本（mock）：從回答取值、判斷是發問還是回答。能吃講者以外的答案。"""
from __future__ import annotations

import itertools
import json
import re

from ...llm.types import LLMResponse, ToolCall
from . import service

_ids = itertools.count(1)
MARK = "【企業開戶模組】"
ASK = re.compile(r"[？?]|什麼|為何|為什麼|如何|怎麼|嗎|要不要|需不需要|可以.*嗎|多久")
NAME = r"[一-鿿]{2,4}"


def _wan(t: str) -> int | None:
    m = re.search(r"(\d+(?:\.\d+)?)\s*億", t)
    if m:
        return int(float(m.group(1)) * 1e8)
    m = re.search(r"(\d[\d,]*(?:\.\d+)?)\s*萬", t)
    if m:
        return int(float(m.group(1).replace(",", "")) * 10000)
    return None


def extract(text: str, asking: str) -> dict:
    """從一句話取出欄位值；asking＝目前在問的欄位（回答沒有關鍵字時用）。"""
    t = text.strip().rstrip("。.")
    v: dict = {}
    m = re.search(r"(?<!\d)(\d{8})(?!\d)", t)
    if m:
        v["tax_id"] = m.group(1)
    m = re.search(r"([一-鿿A-Za-z0-9]{2,20}?(?:股份有限公司|有限公司|企業社|商行|工作室|實業社))", t)
    if m and not re.match(r"(我們|本|貴)?公司$", m.group(1)):
        v["name"] = re.sub(r"^(我們是|我們|公司是|公司叫|叫做|叫|是|為)", "", m.group(1))
    for org, pat in (("股份有限公司", "股份有限公司"), ("有限公司", "有限公司"), ("合夥", "合夥"), ("獨資", "獨資|企業社|商行|工作室|實業社")):
        if re.search(pat, t):
            v["org"] = org
            break
    m = re.search(rf"(?:代表人|負責人|董事長)\s*(?:是|為|叫|：|:)?\s*({NAME})", t)
    if m:
        v["rep"] = m.group(1)
    elif asking == "rep" and re.fullmatch(rf"(?:是|叫|為)?\s*({NAME})", t):
        v["rep"] = re.sub(r"^(是|叫|為)", "", t)
    if (re.search(r"資本", t) or asking in ("capital", "founded")) and _wan(t):
        v["capital"] = _wan(t)
    m = re.search(r"(\d{4})\s*年(?:\s*(\d{1,2})\s*月)?(?:\s*(\d{1,2})\s*日)?(?:\s*設立|\s*成立)?", t) or re.search(r"民國\s*(\d{2,3})\s*年(?:\s*(\d{1,2})\s*月)?", t)
    if m and (re.search(r"設立|成立|登記", t) or asking in ("capital", "founded")):
        y = int(m.group(1)) + (1911 if int(m.group(1)) < 1000 else 0)
        v["founded"] = f"{y} 年" + (f" {int(m.group(2))} 月" if m.group(2) else "")
    if asking in ("address", "office") and re.search(r"[市縣].*[路街道段號]", t):
        parts = re.split(r"[；;]|，?(?:主要)?營業處所(?:為|是|在)?", t)
        addr = re.sub(r"^(登記地址|地址)(?:為|是|在)?[：:]?", "", parts[0]).strip("，, ")
        v["address"] = addr
        other = parts[1].strip("，, ") if len(parts) > 1 else ""
        v["office"] = addr if not other or re.search(r"相同|同上|一樣", other) else other
    if asking == "officers" and not v:
        v["officers"] = "、".join(x for x in re.split(r"[、，,；;\s]+", re.sub(r"(董事長|董事|監察人|總經理|經理人|經理|是|為|分別)", " ", t)) if x)
    if asking == "industry" and not v:
        v["industry"] = re.sub(r"^(我們|公司|主要)?(是|做|從事|經營)?", "", t)
    if asking == "source" and not v:
        v["source"] = t
    for k, pat in (("purpose", {"營業收付": "收付|貨款|營業", "薪資轉帳": "薪資|薪轉|發薪", "貸款撥還款": "貸款|撥款|還款"}),):
        if asking == k or re.search("開戶.*(用途|目的)|用來|用於", t):
            hit = next((o for o, p in pat.items() if re.search(p, t)), None)
            if hit:
                v[k] = hit
    amt = _wan(t)
    if amt and (asking == "volume" or re.search(r"每月|往來", t)):
        v["volume"] = next(o["label"] for o in service.engine.policy()["volume_options"] if o["max"] is None or amt <= o["max"])
    yes, no = re.search(r"^(是|有|會|對)", t), re.search(r"^(否|無|沒有|不是|不會|沒)", t)
    for k, y, n in (("offshore", "有", "無"), ("cash", "有", "無"), ("pep", "是", "否"), ("us", "是", "否")):
        if asking == k and (yes or no):
            v[k] = y if yes and not no else n
    if asking == "tax":
        v["tax"] = "臺灣" if re.search(r"台灣|臺灣|中華民國|本國", t) else "其他"
    if asking in ("account", "ebank"):
        if re.search(r"活期|存款", t):
            v["account"] = "活期存款"
        if re.search(r"網銀|網路銀行|要|申請|是", t) and not re.search(r"不", t):
            v["ebank"] = "申請"
        elif re.search(r"不", t):
            v["ebank"] = "不申請"
    opts = service.FIELDS.get(asking, (None, None, None))[2]
    if opts and t in opts:
        v[asking] = t
    return v


def holders(text: str) -> list[dict]:
    rows = []
    for m in re.finditer(rf"({NAME}(?:有限公司|股份有限公司)?)\s*(?:持股)?\s*(\d+(?:\.\d+)?)\s*(%|％|成)", text):
        pct = float(m.group(2)) * (10 if m.group(3) == "成" else 1)
        rows.append({"name": re.sub(r"^(股東|和|與|及)", "", m.group(1)), "pct": pct, "natural": not m.group(1).endswith("公司")})
    return rows


def pick(text: str) -> tuple[str, dict]:
    from ... import state
    at = state.get()["at"]
    miss = service.missing(at) if at else []
    asking = miss[0] if miss else ""
    if re.search(r"真人|回電|找行員|專員", text):
        return "book_callback", {}
    hs = holders(text)
    if hs and at in ("company", "ubo") and not ASK.search(text):
        return "set_shareholders", {"rows": hs}
    if ASK.search(text) and not re.fullmatch(r"(是|否|有|無|沒有)[。！!]?", text.strip()):
        if re.search(r"進度|到哪|下一步", text):
            return "status", {}
        return "answer_question", {"question": text}
    v = extract(text, asking)
    v = {k: x for k, x in v.items() if k in service.STEP_FIELDS.get(at, [])} or ({k: x for k, x in v.items()} if at == "company" else {})
    if v:
        return "save_answer", {"values": v}
    return "status", {}  # 抽不到值：照問句順序再問一次


def complete(system: str, messages: list, tools: list) -> LLMResponse:
    last = messages[-1]["content"]
    results = [b for b in last if b.get("type") == "tool_result"]
    if results:
        says = [json.loads(b["content"]).get("say", "") for b in results]
        t = "\n".join(s for s in says if s) or "查無相關資料，請預約行員回電。"
        return LLMResponse(content=[{"type": "text", "text": t}], text=t, provider="mock", model="mock-biz-account")
    text = next((b["text"] for b in reversed(last) if b.get("type") == "text"), "")
    lines = text.splitlines()
    name, args = pick(lines[-1] if lines else "")
    call = ToolCall(id=f"mock-ba-{next(_ids)}", name=name, input=args)
    return LLMResponse(content=[{"type": "tool_use", "id": call.id, "name": name, "input": args}], text="", tool_calls=[call],
                       stop_reason="tool_use", provider="mock", model="mock-biz-account")
