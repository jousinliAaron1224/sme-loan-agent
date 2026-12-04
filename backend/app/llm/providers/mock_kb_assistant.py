"""知識庫助理的離線 mock 劇本（F-249，README 21.4.5）：mock provider 看到工具清單有 open_bank_doc 時改用這裡。

每一輪：search_bank_docs →（找到才）open_bank_doc → 回答。回答裡的引用 ID 一律從這一輪的工具結果抓，
沒出現過的句子整句拿掉（鐵律 32）。
  K1 高齡客戶推介：搜「高齡 推介」→ 打開 KB-POL-03（標亮 KB-POL-03-04）→ 引用 KB-POL-03-xx、KB-REG-03-xx。
  K2 授信核決權限：搜「核決權限」→ 打開 KB-CR-04（標亮 KB-CR-04-03）→ 依問題裡的金額回答；
     追問「那 1 億呢？」（問句沒有主題）沿用上一題的主題，重新搜、重新打開。
  K3 / 查不到：search_bank_docs 回 not_found → 不打開文件，回「知識庫裡沒有找到相關的規定」。
  其他問題：照真實檢索結果打開第一名的文件，回固定句型。
文件內容只會被摘錄進回覆，不會影響要呼叫哪個工具（鐵律 7）。
"""
from __future__ import annotations

import re

from ..types import LLMResponse, Message, ToolCall, ToolSpec
from .mock_provider import _current_turn, _load, _text_of

TOOL_NAME = "open_bank_doc"
MODEL = "mock-script-v1"
NOT_FOUND = ("知識庫裡沒有找到相關的規定。可以換個問法（例如用規定名稱或關鍵字），"
             "或說明要查哪一類文件（內規、法規、商品、案例、常見問題）。")

_PASSAGE = re.compile(r"<passage ([^>]*)>\n(.*?)\n</passage>", re.S)
_ATTR = re.compile(r'(\w+)="([^"]*)"')
_AMOUNT = re.compile(r"(\d[\d,]*(?:\.\d+)?)\s*(億|萬)")

# 主題：判斷關鍵字、搜尋字串、要打開的文件、要標亮的段落
TOPICS = {
    "elderly": (("高齡", "65 歲", "65歲", "老人", "長者"), "高齡 推介", "KB-POL-03", "KB-POL-03-04"),
    "approval": (("核決", "誰核", "核定", "審議"), "核決權限", "KB-CR-04", "KB-CR-04-03"),
}

# K1 回答：(引用 ID, 句子)；這一輪工具結果沒有這個 ID 就不講這句
ELDERLY_LINES = (
    ("KB-POL-03-01", "高齡客戶是指年滿 65 歲以上的客戶"),
    ("KB-POL-03-02", "推介時要用白話、一次講一個重點，並請客戶用自己的話複述，確認真的理解"),
    ("KB-POL-03-03", "不能新推介 RR5 商品，即使客戶的風險屬性是積極型也一樣"),
    ("KB-POL-03-04", "閉鎖期超過 12 個月、或提前贖回會有損失的商品，要說明多久才能拿回錢、提前拿回會損失多少，並取得客戶確認"),
    ("KB-POL-03-05", "資金來自定存或保單解約時，要記錄是客戶本人的意願"),
    ("KB-REG-03-02", "銀行公會的自律規範也要求考量客戶年齡與理解能力，評估商品是否適合"),
)

# K2：KB-CR-04-03 核決權限表（萬元）：(評等, 擔保別, 分行經理上限, 區域授信中心上限)；None＝無核決權限
APPROVAL_ROWS = (
    ("評等 1～6 擔保授信", 1000, 5000),
    ("評等 1～6 無擔保授信（含信保）", 500, 3000),
    ("評等 7～8", None, 3000),
    ("評等 9～10", None, None),
)


def is_kb_assistant(tools: list[ToolSpec]) -> bool:
    """mock provider 分派用：工具清單有 open_bank_doc 就是知識庫助理。"""
    return any(t.name == TOOL_NAME for t in tools)


def _call(n: int, idx: int, name: str, args: dict, thought: str) -> LLMResponse:
    call_id = f"mock_{n}_{name}_{idx}"
    content = [{"type": "text", "text": thought}, {"type": "tool_use", "id": call_id, "name": name, "input": args}]
    return LLMResponse(content=content, text=thought, tool_calls=[ToolCall(call_id, name, args)],
                       stop_reason="tool_use", provider="mock", model=MODEL)


def _reply(text: str) -> LLMResponse:
    return LLMResponse(content=[{"type": "text", "text": text}], text=text, stop_reason="end_turn",
                       provider="mock", model=MODEL)


def _passages(block: dict | None) -> list[dict]:
    """工具結果（render_for_model 後的 <documents> 文字）裡的段落：id、title、section、doc_id、text。"""
    out = []
    for attrs, text in _PASSAGE.findall((block or {}).get("content") or ""):
        p = dict(_ATTR.findall(attrs))
        p["text"] = text
        p["doc_id"] = p.get("id", "").rsplit("-", 1)[0]
        out.append(p)
    return out


def _topic_of(text: str) -> str | None:
    for key, (words, *_rest) in TOPICS.items():
        if any(w in text for w in words):
            return key
    return None


def _topic(messages: list[Message], question: str) -> str | None:
    """這一題的主題；問句本身沒有主題（追問「那 1 億呢？」）就往前找上一題的主題。"""
    topic = _topic_of(question)
    if topic:
        return topic
    if not (question.strip().startswith("那") or "呢" in question):  # 不像追問：當新問題
        return None
    for msg in reversed(messages):
        if msg["role"] == "user":
            text = _text_of(msg).strip()
            if text and text != question:
                return _topic_of(text)
    return None


def _amount_wan(text: str) -> float | None:
    m = _AMOUNT.search(text or "")
    if not m:
        return None
    value = float(m.group(1).replace(",", ""))
    return value * 10000 if m.group(2) == "億" else value


def _wan(x: float) -> str:
    return f"{x / 10000:g} 億元" if x >= 10000 and x % 10000 == 0 else f"{x:,.0f} 萬元"


def _level(amount: float, branch: float | None, region: float | None) -> str:
    if region is None:
        return "一律由總行授信審議委員會核定"
    if branch is not None and amount <= branch:
        return "分行經理"
    if amount <= region:
        return "區域授信中心"
    return "總行授信審議委員會"


def _approval_answer(question: str, known: dict[str, dict]) -> str:
    if "KB-CR-04-03" not in known:
        return ""
    amount = _amount_wan(question)
    if amount is None:
        lines = ["核決層級看三件事：本案額度、是否擔保、內部評等，依核決權限表對應 [KB-CR-04-03]。"]
    else:
        parts = "；".join(f"{name}：{_level(amount, b, r)}" for name, b, r in APPROVAL_ROWS)
        lines = [f"授信 {_wan(amount)} 的核決層級依評等與擔保而定——{parts} [KB-CR-04-03]。"]
    if "KB-CR-04-04" in known:
        lines.append("只有信保或保證人的視為無擔保授信；額度或擔保改了，核決層級要重算 [KB-CR-04-04]。")
    if "KB-CR-04-06" in known:
        lines.append("利害關係人無擔保授信不得承作，擔保授信達 1,000 萬元要另標需董事會決議 [KB-CR-04-06]。")
    lines.append("右邊已打開〈核決權限表〉，標亮核決權限表那一段。")
    return "".join(lines)


def _elderly_answer(known: dict[str, dict]) -> str:
    lines = [f"{text} [{pid}]。" for pid, text in ELDERLY_LINES if pid in known]
    if not lines:
        return ""
    return "".join(lines) + "右邊已打開〈高齡客戶服務內規〉，標亮「天期與流動性」那一段。"


def complete(system: str, messages: list[Message], tools: list[ToolSpec]) -> LLMResponse:
    question, calls, results = _current_turn(messages)
    n = len(messages)
    topic = _topic(messages, question)
    _words, query, prefer_doc, prefer_section = TOPICS.get(topic, ((), question.strip(), None, None))

    searches = [c for c in calls if c["name"] == "search_bank_docs"]
    opens = [c for c in calls if c["name"] == TOOL_NAME]
    if not searches:
        return _call(n, len(calls), "search_bank_docs", {"query": query},
                     "先搜尋知識庫，找到相關規定再把文件打開給你看。")

    found = [p for c in searches for p in _passages(results.get(c["id"]))]
    if not found:
        return _reply(NOT_FOUND)

    if not opens:
        doc_ids = [p["doc_id"] for p in found]
        if prefer_doc in doc_ids:
            doc_id, section = prefer_doc, prefer_section
        else:
            doc_id, section = found[0]["doc_id"], found[0]["id"]
        return _call(n, len(calls), TOOL_NAME, {"doc_id": doc_id, "section_id": section},
                     f"最相關的是 {doc_id}，打開放在右邊、標亮那一段。")

    opened_block = results.get(opens[-1]["id"])
    opened = _passages(opened_block)
    known = {p["id"]: p for p in found + opened}
    if opened_block and opened_block.get("is_error"):
        p = found[0]
        return _reply(f"文件打不開（{_load(opened_block).get('error', '未知錯誤')}）；搜尋最相關的是"
                      f"〈{p.get('title', '')}〉的〈{p.get('section', '')}〉[{p['id']}]。")

    answer = ""
    if topic == "elderly":
        answer = _elderly_answer(known)
    elif topic == "approval":
        answer = _approval_answer(question, known)
    if answer:
        return _reply(answer)
    section = opens[-1]["input"].get("section_id")
    p = known.get(section) or (opened[0] if opened else found[0])
    return _reply(f"我找到最相關的是〈{p.get('title', '')}〉的〈{p.get('section', '')}〉，"
                  f"請看右邊標亮的段落 [{p['id']}]。")
