"""需要模型改寫文字的地方：整理口語、徵信報告段落。一律先有程式產生的版本；模型版通過檢查才採用，並快取。"""
from __future__ import annotations

import hashlib
import json
import re
import threading

from . import state
from .llm import guard
from .llm.gateway import get_gateway
from .llm.types import LLMError

_cache: dict[str, str] = {}
_FILLER = re.compile(r"^(那個|就是說?|然後|嗯+|啊+|其實|欸|因為)+")
REPORT_SYSTEM = (
    "你是銀行企金的徵信報告撰稿助理，用正體中文、授信用語。只改寫使用者給的段落，讓文字通順精簡；"
    "不得新增任何數字、事實、原因或結論；不得判斷准駁；原因未明的寫「待 RM 確認」。"
    "輸出 JSON 物件，鍵與輸入相同、值為改寫後的段落，不要輸出其他文字。")
ORGANIZE_SYSTEM = ("把企業主的口語整理成給行員看的條列，每行以「・」開頭，最多 4 行，正體中文。"
                   "只整理原話，不新增任何資訊、數字或判斷。只輸出條列。")


def _plain_bullets(text: str) -> str:
    parts = [_FILLER.sub("", p.strip()) for p in re.split(r"[。；;！!？?\n]+|，(?=.{6,})", text)]
    parts = [p for p in parts if p]
    return "\n".join(f"・{p}" for p in parts) if parts else text


def _ask(system: str, user: str, facts) -> str | None:
    gw = get_gateway()
    if gw.is_mock:
        return None
    key = hashlib.sha256((gw.provider.model + system + user).encode()).hexdigest()
    if key not in _cache:
        try:
            _cache[key] = gw.complete(system, [{"role": "user", "content": [{"type": "text", "text": user}]}], []).text
        except LLMError:
            _cache[key] = ""
    out = _cache[key].strip()
    return out if out and not guard.check(out, facts) else None


def warm(question: str, text: str) -> None:
    """在拿鎖之前先叫模型（結果進快取），避免模型呼叫卡住其他請求。"""
    _ask(ORGANIZE_SYSTEM, _organize_prompt(question, text), [question, text])


def _organize_prompt(question: str, text: str) -> str:
    return f"{'問題：' + question if question else ''}\n企業主說：{text}".strip()


def organize(case_id: str, question: str, text: str) -> str:
    out = _ask(ORGANIZE_SYSTEM, _organize_prompt(question, text), [question, text])
    if out:
        state.audit(case_id, "AI 助理", "整理企業主的回覆", "企業主原話")
    return out or _plain_bullets(text)


def report_texts(case_id: str, base: dict[str, str]) -> dict[str, str]:
    """已經準備好的模型版段落；還沒準備好就回程式版。"""
    ready = state.case(case_id).get("report_texts") or {}
    digest = _digest(base)
    return ready["texts"] if ready.get("digest") == digest else base


def _digest(base: dict[str, str]) -> str:
    return hashlib.sha256(json.dumps(base, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def prepare(case_id: str) -> None:
    from . import report
    with state.LOCK:
        base = report.base_texts(case_id)
    gw = get_gateway()
    if gw.is_mock:
        return
    user = json.dumps(base, ensure_ascii=False, indent=1)
    try:
        raw = gw.complete(REPORT_SYSTEM, [{"role": "user", "content": [{"type": "text", "text": user}]}], []).text
        data = json.loads(raw[raw.index("{"): raw.rindex("}") + 1])
    except (LLMError, ValueError):
        return
    out = {k: (data[k] if isinstance(data.get(k), str) and not guard.check(data[k], v) else v) for k, v in base.items()}
    with state.LOCK:
        c = state.get()["cases"].get(case_id)
        if c is not None:
            c["report_texts"] = {"digest": _digest(base), "texts": out}
            state.audit(case_id, "AI 助理", "撰寫徵信報告初稿", "財報、401、存摺、聯徵")
            state.save()


def prepare_async(case_id: str) -> None:
    state.audit(case_id, "AI 助理", "整理案件、產生徵信報告初稿與待確認問題", "財報、401、存摺、聯徵")
    if not get_gateway().is_mock:
        threading.Thread(target=prepare, args=(case_id,), daemon=True).start()
