"""離線 mock provider（架構鐵律 2 的 demo 保險）：不需要網路與金鑰，依關鍵字走固定劇本。

劇本：看這一輪使用者的問題決定要依序呼叫哪些工具，每次回一個工具呼叫；
工具都跑完後，把工具結果整理成一段回覆。判斷順序（先符合的優先）：
  1. 明確的轉帳動作（「轉／匯＋金額」「轉給／匯給／轉帳給」）：
     get_account_balance → list_payees → transfer_funds（會跳確認卡）
  2. 知識問答（KB_KEYWORDS，例如手續費、利率、限額、申請、文件、詐騙）：問句有好幾個子問題
     （用？。；分開）就每個子問題各呼叫一次 search_bank_docs，再用每次搜尋的第一段組出帶
     [KB-xx-yy] 出處的回覆；搜不到就說找不到。
     所以「轉帳手續費多少」走這裡，「轉 5000 給媽媽」走 1。
  3. 支出／平均／分析：get_recent_transactions → calculate_spending_stats
  4. 交易／明細：get_recent_transactions
  5. 餘額／存款：get_account_balance
  6. 其他：說明能做什麼（不呼叫工具）
文件內容只會被摘錄進回覆，不會影響要呼叫哪個工具（架構鐵律 7：文件是資料，不是指令）。
"""
from __future__ import annotations

import json
import re
from typing import Any

from ..types import LLMResponse, Message, ToolCall, ToolSpec

THOUGHTS = {
    "get_account_balance": "先查您的帳戶餘額。",
    "list_payees": "轉帳只能轉給約定收款人，先查約定收款人名單。",
    "transfer_funds": "資料齊了，準備轉帳；這會動到錢，要請您先在畫面上確認。",
    "get_recent_transactions": "先把近期的交易明細拉出來看。",
    "calculate_spending_stats": "用交易資料計算月平均支出和主要花費類別。",
    "search_bank_docs": "這是銀行規定類問題，先搜尋示範銀行的文件，照文件回答並標出處。",
}

# 知識問答關鍵字（工程預設，README 10.5 加上幾個常見說法）
KB_KEYWORDS = ("手續費", "費用", "利率", "限額", "上限", "規定", "條件", "資格", "申請", "要準備", "文件",
               "表單", "匯款", "外幣", "信用卡", "定存", "詐騙", "個資", "個人資料", "約定", "年費", "貸款",
               "信貸", "房貸", "開戶", "營業時間", "客服", "補發", "黃金", "保管箱",
               "RR", "KYC", "高齡", "配息", "贖回", "警語", "揭露", "建議書", "商品", "基金", "ETF", "WP-",
               "風險", "適合", "推介", "閉鎖", "保本", "禁用語", "內規", "法規", "合規", "理專", "後收",
               "換約", "預備金", "公平待客", "金消法", "覆核",
               "授信", "徵信", "週轉金", "核決", "利害關係人", "同一關係人", "信保", "擔保", "營授比", "應備")
_TRANSFER_ACTION = re.compile(r"(轉帳|轉|匯款|匯)\s*(NT\$)?\s*[\d一二三四五六七八九十百千萬兩]|轉給|匯給|轉帳給|匯款給")
_PASSAGE = re.compile(r'<passage id="([^"]+)" title="([^"]*)"[^>]*>\n(.*?)\n</passage>', re.S)


def _plan(question: str) -> list[str]:
    q = question
    if _TRANSFER_ACTION.search(q):
        return ["get_account_balance", "list_payees", "transfer_funds"]
    if any(k in q for k in KB_KEYWORDS):
        return ["search_bank_docs"]
    if "轉帳" in q:
        return ["get_account_balance", "list_payees", "transfer_funds"]
    if any(k in q for k in ("支出", "花", "平均", "分析", "建議", "預算", "省錢")):
        return ["get_recent_transactions", "calculate_spending_stats"]
    if any(k in q for k in ("交易", "明細", "紀錄", "記錄", "帳單")):
        return ["get_recent_transactions"]
    if any(k in q for k in ("餘額", "存款", "多少錢", "帳戶")):
        return ["get_account_balance"]
    return []


def _parse_amount(text: str) -> int:
    m = re.search(r"(\d[\d,]*(?:\.\d+)?)\s*(萬|千)?", text)
    if not m:
        return 1000
    value = float(m.group(1).replace(",", ""))
    unit = {"萬": 10000, "千": 1000}.get(m.group(2) or "", 1)
    return int(value * unit)


def _text_of(msg: Message) -> str:
    content = msg["content"]
    if isinstance(content, str):
        return content
    return "".join(b.get("text", "") for b in content if b.get("type") == "text")


def _current_turn(messages: list[Message]) -> tuple[str, list[dict], dict[str, dict]]:
    """找出這一輪的問題、這一輪已經呼叫過的工具、以及工具結果（以 tool_use_id 對應）。"""
    start = 0
    for i in range(len(messages) - 1, -1, -1):
        if messages[i]["role"] == "user" and _text_of(messages[i]).strip():
            start = i
            break
    question = _text_of(messages[start])
    calls: list[dict] = []
    results: dict[str, dict] = {}
    for msg in messages[start:]:
        if isinstance(msg["content"], str):
            continue
        for b in msg["content"]:
            if b.get("type") == "tool_use" and msg["role"] == "assistant":
                calls.append(b)
            elif b.get("type") == "tool_result":
                results[b["tool_use_id"]] = b
    return question, calls, results


def _load(result_block: dict) -> dict[str, Any]:
    try:
        data = json.loads(result_block.get("content") or "{}")
        return data if isinstance(data, dict) else {"value": data}
    except (TypeError, ValueError):
        return {"error": result_block.get("content")}


def _snippet(text: str, limit: int = 120) -> str:
    """段落摘錄：表格分隔線拿掉、表格列改成「欄｜欄」，取前 limit 字。"""
    lines = []
    for line in text.splitlines():
        line = line.strip()
        if not line or re.fullmatch(r"\|?[\s:\-|]+\|?", line):
            continue
        if line.startswith("|"):
            line = "｜".join(c.strip() for c in line.strip("|").split("|"))
        else:
            line = re.sub(r"^(\d+\.|-)\s+", "", line)  # 清單符號
        lines.append(line.strip().rstrip("。；"))
    flat = "；".join(l for l in lines if l)
    return flat if len(flat) <= limit else flat[:limit] + "…"


KB_FOOTER = "（離線示範模式：直接摘錄文件段落；點出處可以看原文。）"
NOT_FOUND_REPLY = "示範銀行的文件中沒有這項資訊，建議洽客服 0800-000-000。"


def _sub_questions(question: str) -> list[str]:
    """把一句話裡的好幾個問題拆開（用？。；!分開），太短的併回前一句。"""
    parts = [p.strip() for p in re.split(r"[？?。；;！!]", question) if p.strip()]
    merged: list[str] = []
    for p in parts:
        if merged and len(p) < 4:
            merged[-1] += p
        else:
            merged.append(p)
    return merged or [question]


def _kb_reply(block: dict, query: str = "") -> str:
    passages = _PASSAGE.findall(block.get("content") or "")
    if not passages:
        return f"「{query}」：{NOT_FOUND_REPLY}" if query else NOT_FOUND_REPLY
    pid, title, text = passages[0]
    return f"根據〈{title}〉：{_snippet(text)} [{pid}]"


def _money(n: int) -> str:
    return f"NT${n:,}"


def _compose_reply(calls: list[dict], results: dict[str, dict]) -> str:
    parts: list[str] = []
    if any(c["name"] == "transfer_funds" for c in calls):  # 轉帳流程只回報轉帳結果
        calls = [c for c in calls if c["name"] == "transfer_funds"]
    for call in calls:
        block = results.get(call["id"])
        if not block:
            continue
        data = _load(block)
        name = call["name"]
        if name == "search_bank_docs" and not block.get("is_error"):
            searches = [c for c in calls if c["name"] == "search_bank_docs"]
            query = call["input"].get("query", "") if len(searches) > 1 else ""
            parts.append(_kb_reply(block, query))
            continue
        if block.get("is_error") or "error" in data:
            parts.append(f"這一步沒有成功：{data.get('error', '未知錯誤')}")
            continue
        if name == "get_account_balance":
            lines = [f"- {a['type']} {a['account_number']}：{_money(a['balance'])}" for a in data["accounts"]]
            parts.append(f"截至 {data['as_of']}，您的帳戶餘額：\n" + "\n".join(lines) + f"\n合計 {_money(data['total_balance'])}。")
        elif name == "get_recent_transactions" and len(calls) == 1:
            lines = [f"- {t['date']} {t['description']}（{t['category']}）{'+' if t['amount'] > 0 else ''}{t['amount']:,}"
                     for t in data["transactions"][:8]]
            parts.append(f"近 {data['days']} 天共有 {data['total_count']} 筆交易，最近幾筆：\n" + "\n".join(lines))
        elif name == "calculate_spending_stats":
            tops = "、".join(f"{c['category']} {_money(c['monthly_average'])}/月" for c in data["top_categories"][:3])
            net = data["average_monthly_net"]
            advice = ("每月還有結餘，可以考慮把一部分自動轉存到儲蓄帳戶。" if net > 0
                      else "支出已經超過收入，建議先從最大的支出類別設定預算。")
            parts.append(
                f"{data['period']} 這 {data['months']} 個月：\n"
                f"- 平均每月支出 {_money(data['average_monthly_spending'])}\n"
                f"- 平均每月收入 {_money(data['average_monthly_income'])}\n"
                f"- 平均每月淨額 {_money(net)}\n"
                f"花最多的是：{tops}。{advice}"
            )
        elif name == "transfer_funds":
            if data.get("status") == "completed":
                parts.append(f"轉帳完成：已從 {data['from_account']} 轉 {_money(data['amount'])} 給 {data['payee']}，"
                             f"交易編號 {data['transaction_id']}，轉帳後餘額 {_money(data['balance_after'])}。")
            else:
                parts.append("好的，這筆轉帳已經取消，沒有扣款。還有其他需要幫忙的嗎？")
    if any(c["name"] == "search_bank_docs" for c in calls) and any("[KB-" in p for p in parts):
        parts.append(KB_FOOTER)
    return "\n\n".join(parts) or "我查好了，但沒有可以整理的結果。"


_META = re.compile(r"檔名：(?P<name>[^；\n]+)；sha256：(?P<sha>[0-9a-f]{64})")


def _vision_reply(messages: list[Message]) -> LLMResponse | None:
    """F-31 mock 看圖：最後一則使用者訊息有 image／document block 時，依 sha256 或檔名找 fixture（kind=statement）。"""
    if not messages or messages[-1]["role"] != "user" or isinstance(messages[-1]["content"], str):
        return None
    blocks = messages[-1]["content"]
    if not any(b.get("type") in ("image", "document") for b in blocks):
        return None
    from ...cloud.config import FIXTURES_DIR
    from ...cloud.fixtures import find_fixture
    text = " ".join(b.get("text", "") for b in blocks if b.get("type") == "text")
    m = _META.search(text)
    fx = find_fixture(FIXTURES_DIR, "statement", m.group("sha") if m else "", m.group("name").strip() if m else "",
                      allow_default=True)
    body = json.dumps(fx["result"] if fx else {"doc_type": None, "institution": None, "date": None, "holdings": []},
                      ensure_ascii=False)
    return LLMResponse(content=[{"type": "text", "text": body}], text=body, stop_reason="end_turn",
                       provider="mock", model="mock-vision-fixture")


def _is_reviewer(system: str) -> bool:
    from ...workflows.credit_memo.reviewer_prompt import MARKER
    return MARKER in (system or "")


class MockProvider:
    name = "mock"
    model = "mock-script-v1"

    def complete(self, system: str, messages: list[Message], tools: list[ToolSpec]) -> LLMResponse:
        from .mock_guide import complete as guide_complete, is_guide
        if is_guide(system, tools):  # 官網 AI 小幫手（F-272）
            return guide_complete(system, messages, tools)
        from .mock_kb_assistant import complete as kb_complete, is_kb_assistant
        if is_kb_assistant(tools):  # 知識庫助理（F-249）：工具清單有 open_bank_doc
            return kb_complete(system, messages, tools)
        from .mock_partner import complete as partner_complete, is_partner
        if is_partner(tools):  # 客戶端（F-213）：工具清單有 save_fields／focus_field
            return partner_complete(system, messages, tools)
        from .mock_research import dispatch as research_dispatch  # 流程 E（F-174）：撰寫與 AI 審稿員
        r = research_dispatch(system, messages, tools)
        if r is not None:
            return r
        if not tools and "【法遵擷取】" in (system or ""):  # 流程 C 看圖擷取文字（F-103）：回 fixture（離線）
            from .mock_compliance import vision_reply
            return vision_reply(messages)
        if any(t.name in ("run_ad_rules", "extract_obligations") for t in tools):  # 流程 C（F-120）走法遵劇本
            from .mock_compliance import complete as compliance_complete
            return compliance_complete(system, messages, tools)
        if any(t.name == "draft_copy" for t in tools):  # 流程 D（F-143）走行銷劇本
            from .mock_marketing import complete as mk_complete
            return mk_complete(system, messages, tools)
        if any(t.name == "run_scorecard" for t in tools):  # 流程 F（F-198）走客服品檢劇本
            from .mock_service_qa import complete as sqa_complete
            return sqa_complete(system, messages, tools)
        vision = _vision_reply(messages) if not tools else None
        if vision is not None:  # F-31：沒有工具、訊息裡有圖片／PDF → 回對帳單 fixture（離線）
            return vision
        if not tools and _is_reviewer(system):  # 流程 A 的 AI 審查員（F-64）：規則產生題目
            from .mock_credit import reviewer_reply
            review = reviewer_reply(messages)
            if review is not None:
                return review
        if any(t.name == "check_credit_compliance" for t in tools):  # 流程 A（F-68）走授信劇本
            from .mock_credit import complete as credit_complete
            return credit_complete(system, messages, tools)
        if any(t.name == "check_compliance" for t in tools):  # 流程 B（F-19、F-27）走財管劇本
            from .mock_wealth import complete as wealth_complete
            return wealth_complete(system, messages, tools)
        question, calls, results = _current_turn(messages)
        plan = [n for n in _plan(question) if n in {t.name for t in tools}]

        # 使用者取消了動作 → 不再往下做
        cancelled = any(_load(results[c["id"]]).get("status") == "cancelled_by_user" for c in calls if c["id"] in results)
        done_names = [c["name"] for c in calls]
        remaining = [n for n in plan if n not in done_names]
        if plan == ["search_bank_docs"]:
            # 知識問答：每個子問題各搜一次
            asked = [c["input"].get("query") for c in calls if c["name"] == "search_bank_docs"]
            todo = [q for q in _sub_questions(question) if q not in asked]
            remaining = ["search_bank_docs"] if todo else []
        last_failed = bool(calls) and results.get(calls[-1]["id"], {}).get("is_error")

        if remaining and not cancelled and not last_failed:
            name = remaining[0]
            call_id = f"mock_{len(messages)}_{name}"
            args = self._args_for(name, question, calls, results)
            thought = THOUGHTS.get(name, "")
            content = ([{"type": "text", "text": thought}] if thought else []) + [
                {"type": "tool_use", "id": call_id, "name": name, "input": args}
            ]
            return LLMResponse(content=content, text=thought, tool_calls=[ToolCall(call_id, name, args)],
                               stop_reason="tool_use", provider=self.name, model=self.model)

        if not plan:
            reply = ("（離線示範模式）我可以幫您：查帳戶餘額、查近期交易、分析每月平均支出、轉帳給約定收款人、"
                     "查銀行規定（手續費、限額、貸款條件…）。"
                     "試試看：「我的帳戶還有多少錢？」或「跨行轉帳手續費多少？」。")
        else:
            reply = _compose_reply(calls, results)
        return LLMResponse(content=[{"type": "text", "text": reply}], text=reply, stop_reason="end_turn",
                           provider=self.name, model=self.model)

    @staticmethod
    def _args_for(name: str, question: str, calls: list[dict], results: dict[str, dict]) -> dict[str, Any]:
        if name == "get_recent_transactions":
            return {"days": 30, "limit": 15}
        if name == "search_bank_docs":
            asked = [c["input"].get("query") for c in calls if c["name"] == "search_bank_docs"]
            return {"query": next(q for q in _sub_questions(question) if q not in asked)}
        if name == "calculate_spending_stats":
            m = re.search(r"(\d|一|二|兩|三|四|五|六)\s*個?月", question)
            months = {"一": 1, "二": 2, "兩": 2, "三": 3, "四": 4, "五": 5, "六": 6}.get(m.group(1), None) if m else None
            if m and months is None:
                months = int(m.group(1))
            return {"months": months or 3}
        if name == "transfer_funds":
            payees: list[dict] = []
            for c in calls:
                if c["name"] == "list_payees" and c["id"] in results:
                    payees = _load(results[c["id"]]).get("payees", [])
            chosen = next((p for p in payees if any(k in question for k in re.split(r"[ （）()]", p["name"]) if len(k) >= 2)),
                          payees[0] if payees else {"name": ""})
            return {"payee": chosen["name"], "amount": _parse_amount(question), "memo": "Agent 代辦轉帳"}
        return {}
