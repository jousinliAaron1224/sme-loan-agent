"""F-284 共用步驟引擎（README 23.2／23.4）：狀態機、前進／回上一步、決定點、進度事件。

步驟規則參考 backend/app/partner/steps.py（組員企業端的步驟清單），改成「每個模組一個 Flow 物件、每位行員每個案件一份進度」。
每個模組只寫自己的 backend/app/<module>/guided.py：`FLOW = XxxFlow()`（繼承 BaseFlow），把事件接到**既有的**引擎、工具、API。

鐵律 34：狀態裡不放工具英文名、參數、JSON；「AI 做了什麼」由 labels.ai_did_line 組中文句。
鐵律 35：AI 只在兩個決定點之間跑（next 時的 prepare）；field／select／answer／accept／reject／goto／back
不呼叫模型、不新增對話訊息（Flow.on_event 只改 ctx）。

F-350 步驟不再卡住（第五份 4.3；鐵律 35 的補充）：
- 中間步驟：模組的 can_next 只檢查「沒有就算不出下一步」的必填值；還沒處理的項目（逐項處理、審稿意見、疑點…）
  不擋「下一步」，改由 todo(ctx) 回報，最後一步彙總「還有 N 項沒有處理」＋「前往處理」。
- 逐項處理的步驟：bulk(step, ctx) 回 True → 步驟上方出現「全部採用建議」，按了送 accept_all 事件 → accept_all(step, ctx)。
- 最後送出那一步：只有 blockers(ctx) 擋（一句中文＋「前往處理」）；其他規則降成提醒、不擋。
"""
from __future__ import annotations

import os
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Iterator

from . import labels
from .types import Basis, ChatMsg, Component, GuidedState, ProgressNode, Step, StopAction


class GuidedError(Exception):
    """行員操作不合法（步驟沒開放、必填未完成…）；API 回 error 事件，狀態不變。"""


@dataclass
class Task:
    """進度軸的一段：AI 在決定點之間要跑的事。fn() 回傳中文結果摘要（放進「AI 做了什麼」）。"""
    tool: str                     # 工具名（只用來查中文對照，不上畫面）
    fn: Callable[[], str]
    activity: str = ""            # 一行「正在做什麼」；空白用 labels 的預設
    eta_seconds: int | None = None
    basis: list[Basis] = field(default_factory=list)


class BaseFlow:
    """模組要覆寫的方法。ctx 是模組自己的 dict（案件資料、行員填的值、工具結果…），引擎不看內容。"""

    module: str = ""
    final_label: str = "送出"

    # ── 資料 ──
    def load(self, subject_id: str, user: dict) -> dict:
        """讀案件，回傳 ctx。找不到 → raise KeyError。"""
        raise NotImplementedError

    def title(self, ctx: dict) -> str:
        return ""

    # ── 每一步的內容 ──
    def components(self, step: str, ctx: dict) -> list[Component]:
        return []

    def summary(self, step: str, ctx: dict) -> str:
        return ""

    def can_next(self, step: str, ctx: dict) -> bool:
        return True

    def stop(self, step: str, ctx: dict) -> tuple[str, list[StopAction]] | None:
        """停止（KYC 過期、缺件、拒絕往來）：回 (原因一句話, 按鈕)；沒事回 None。"""
        return None

    def inputs(self, step: str, ctx: dict) -> Any:
        """這一步的結果取決於哪些值；和確認當時不同 → 需重新確認（stale）。"""
        return None

    # ── AI 先跑（進入這一步前；只有這裡與 recap/say/answer 可以呼叫模型）──
    def prepare(self, step: str, ctx: dict) -> Iterator[Task]:
        return iter(())

    # ── 對話 ──
    def say(self, step: str, ctx: dict) -> tuple[str, list[str]]:
        """進到這一步時 Agent 的提問＋2～4 個選項（文字放 mock_guided.py）。"""
        return "", []

    def recap(self, step: str, ctx: dict) -> str:
        """按「下一步」後的一則總結（≤ 60 字）。"""
        return ""

    def answer(self, text: str, ctx: dict) -> str:
        """行員打字發問：回答，不改步驟。"""
        return "已收到問題，請參考目前步驟的內容。"

    # ── 事件（不呼叫模型）──
    def on_event(self, event: str, value: dict, ctx: dict) -> None:
        """field／select／answer／accept／reject：改 ctx。選項按鈕送 select，value={"option": 文字}。"""

    def submit(self, ctx: dict) -> str:
        """最後一步送出：呼叫既有的送出 API／工具，回傳對話裡的一句話。"""
        return "已送出。"

    # ── F-350 步驟不再卡住 ──
    def todo(self, ctx: dict) -> list[dict]:
        """還沒處理的項目（不擋）：[{"text": 一句中文, "step": 步驟 id}]；最後一步彙總、每項「前往處理」。"""
        return []

    def blockers(self, ctx: dict) -> list[dict]:
        """送出時還會擋的關卡（第五份 4.3 表）：[{"text": 一句中文, "step": 步驟 id}]；有任何一項 → 送出停用。"""
        return []

    def bulk(self, step: str, ctx: dict) -> bool:
        """這一步要不要顯示「全部採用建議」（逐項處理、還有沒處理的項目時回 True）。"""
        return False

    def accept_all(self, step: str, ctx: dict) -> None:
        """「全部採用建議」：把這一步還沒處理的項目都設成採用建議（不呼叫模型）；行員之後仍可個別改。"""


@dataclass
class Session:
    flow: BaseFlow
    subject_id: str
    ctx: dict
    at: str
    stage: str = "drafting"
    signed: dict[str, Any] = field(default_factory=dict)
    ai_did: dict[str, list[str]] = field(default_factory=dict)
    basis: dict[str, list[Basis]] = field(default_factory=dict)
    chat: list[ChatMsg] = field(default_factory=list)
    progress: list[ProgressNode] = field(default_factory=list)
    focus: dict | None = None
    confirm: dict | None = None

    # ── 步驟狀態 ──
    @property
    def ids(self) -> list[str]:
        return labels.step_ids(self.flow.module)

    def _signed_ok(self, step: str) -> bool:
        return step in self.signed and self.signed[step] == self.flow.inputs(step, self.ctx)

    def frontier(self) -> str:
        return next((k for k in self.ids if not self._signed_ok(k)), self.ids[-1])

    def reachable(self, step: str) -> bool:
        return step in self.ids and (step in self.signed or step == self.frontier())

    def status(self, step: str) -> str:
        if self.stage == "submitted":
            return "done"
        if step == self.at and self.flow.stop(step, self.ctx):
            return "stopped"
        if step == self.at:
            return "current"
        if step in self.signed:
            return "done" if self._signed_ok(step) else "stale"
        return "locked"

    def say(self, text: str, step: str, options: list[str] | None = None, who: str = "agent") -> None:
        if text:
            self.chat.append({"id": len(self.chat) + 1, "who": who, "text": text, "options": options or [], "step_id": step})

    # ── 轉成前端格式 ──
    def to_state(self) -> GuidedState:
        f, ids = self.flow, self.ids
        steps: list[Step] = []
        for i, sid in enumerate(ids):
            st = self.status(sid)
            stop = f.stop(sid, self.ctx) if sid == self.at else None
            is_open = sid == self.at and self.stage != "submitted"
            final = sid == ids[-1]
            block = f.blockers(self.ctx) if is_open and final else []
            todo = ([{**t, "block": True} for t in block] + [{**t, "block": False} for t in f.todo(self.ctx)]) if is_open and final else []
            steps.append({
                "id": sid, "no": i + 1, "title": labels.step_title(f.module, sid), "status": st, "open": is_open,
                "can_open": self.stage != "submitted" and self.reachable(sid) and not is_open,
                "summary": f.summary(sid, self.ctx) if (sid in self.signed or self.stage == "submitted") else "",
                "stop_reason": stop[0] if stop else None, "stop_actions": stop[1] if stop else [],
                "components": f.components(sid, self.ctx) if is_open else [],
                "ai_did": self.ai_did.get(sid, []), "basis": self.basis.get(sid, []),
                "can_back": is_open and i > 0,
                "can_next": is_open and not stop and f.can_next(sid, self.ctx) and not block,
                "final": final, "final_label": f.final_label,
                "bulk": is_open and f.bulk(sid, self.ctx), "todo": todo,
            })
        return {
            "module": f.module, "subject_id": self.subject_id, "title": f.title(self.ctx), "at": self.at,
            "stage": self.stage, "steps": steps, "progress": self.progress, "chat": self.chat,
            "focus": self.focus, "confirm": self.confirm,
        }


def _delay() -> float:
    """mock 模式每段刻意停一下（工程預設 1.2 秒），demo 看得到在動；測試與真模型不停。"""
    if "PYTEST_CURRENT_TEST" in os.environ:
        return 0.0
    try:
        from ..config import load_settings
        if load_settings().llm_provider != "mock":
            return 0.0
    except Exception:
        pass
    return float(os.getenv("GUIDED_DELAY", "1.2"))


# ── 每位行員每個案件一份進度（記憶體；重置 Demo 時 reset_all）──
_SESSIONS: dict[tuple[str, str, str], Session] = {}


def reset_all() -> None:
    _SESSIONS.clear()


def _key(flow: BaseFlow, subject_id: str, user: dict) -> tuple[str, str, str]:
    return (flow.module, subject_id, str(user.get("user_id") or user.get("username") or "anon"))


def run_tasks(s: Session, step: str, delay: float | None = None) -> Iterator[dict]:
    """跑 prepare(step) 的每一段，逐段回 progress 事件；結果句進「AI 做了什麼」。"""
    tasks = list(s.flow.prepare(step, s.ctx))
    if not tasks:
        return
    wait = _delay() if delay is None else delay
    s.progress = [{"stage": f"{step}-{i}", "label": labels.tool_label(t.tool), "status": "todo",
                   "activity": t.activity or labels.tool_activity(t.tool), "eta_seconds": t.eta_seconds, "done_at": ""}
                  for i, t in enumerate(tasks)]
    did = s.ai_did.setdefault(step, [])
    did.clear()
    s.basis[step] = []
    for node, t in zip(s.progress, tasks):
        node["status"] = "running"
        yield {"type": "progress", "progress": s.progress}
        if wait:
            time.sleep(wait)
        result = t.fn()
        node["status"] = "done"
        node["done_at"] = time.strftime("%H:%M")
        did.append(labels.ai_did_line(t.tool, result))
        s.basis[step].extend(t.basis)
    yield {"type": "progress", "progress": s.progress}


def _enter(s: Session, step: str, delay: float | None = None) -> Iterator[dict]:
    s.at = step
    yield from run_tasks(s, step, delay)
    s.progress = []
    text, options = s.flow.say(step, s.ctx)
    s.say(text, step, options)


def open_session(flow: BaseFlow, subject_id: str, user: dict) -> Session:
    """GET：沒有進度就建一份，第 1 步的 AI 準備直接跑完（不停頓）。"""
    k = _key(flow, subject_id, user)
    if k not in _SESSIONS:
        ctx = flow.load(subject_id, user)
        s = Session(flow=flow, subject_id=subject_id, ctx=ctx, at=labels.step_ids(flow.module)[0])
        for _ in _enter(s, s.at, delay=0):
            pass
        _SESSIONS[k] = s
    return _SESSIONS[k]


def handle(flow: BaseFlow, subject_id: str, user: dict, event: str, value: dict | None) -> Iterator[dict]:
    """事件 → NDJSON 事件串：progress*、（error）、state、done。"""
    value = value or {}
    if event == "restart":
        hook = getattr(flow, "on_restart", None)
        if hook:
            hook(subject_id)  # 模組自己的資料也要回到初始（例：行銷已派發的活動）
        _SESSIONS.pop(_key(flow, subject_id, user), None)
        s = open_session(flow, subject_id, user)
        yield {"type": "state", "state": s.to_state()}
        yield {"type": "done"}
        return
    s = open_session(flow, subject_id, user)
    try:
        yield from _apply(s, event, value)
    except GuidedError as e:
        yield {"type": "error", "message": str(e)}
    s.progress = []
    yield {"type": "state", "state": s.to_state()}
    yield {"type": "done"}


def _apply(s: Session, event: str, value: dict) -> Iterator[dict]:
    f, ids = s.flow, s.ids
    if s.stage == "submitted":
        raise GuidedError("已送出，不能再修改")
    s.focus = None
    if event == "next":
        step = s.at
        if f.stop(step, s.ctx):
            raise GuidedError(f.stop(step, s.ctx)[0])  # type: ignore[index]
        if step == ids[-1]:
            raise GuidedError("請按送出")
        if not f.can_next(step, s.ctx):
            raise GuidedError("尚有必填項目")
        s.signed[step] = f.inputs(step, s.ctx)
        recap = f.recap(step, s.ctx)
        nxt = s.frontier()
        # 第一次進入或需重新確認（stale）才跑 AI；回上一步後再前進、沒受影響的不重跑
        if not (nxt in s.ai_did and nxt not in s.signed):
            yield from run_tasks(s, nxt)
        s.at = nxt
        text, options = f.say(nxt, s.ctx)
        s.say(" ".join(x for x in (recap, text) if x), nxt, options)
    elif event == "back":
        i = ids.index(s.at)
        if i == 0:
            raise GuidedError("已是第一步")
        s.at = ids[i - 1]
    elif event == "goto":
        step = str(value.get("step", ""))
        if not s.reachable(step):
            raise GuidedError("此步驟尚未開放")
        s.at = step
    elif event == "submit":
        if s.at != ids[-1] or f.stop(s.at, s.ctx) or not f.can_next(s.at, s.ctx):
            raise GuidedError("尚未完成，不能送出")
        block = f.blockers(s.ctx)
        if block:
            raise GuidedError(str(block[0].get("text") or "尚未完成，不能送出"))
        s.signed[s.at] = f.inputs(s.at, s.ctx)
        s.say(f.submit(s.ctx), s.at)
        s.stage = "submitted"
    elif event == "accept_all":
        f.accept_all(s.at, s.ctx)
    elif event in ("field", "select", "answer", "accept", "reject"):
        f.on_event(event, value, s.ctx)
        if value.get("component_id"):
            s.focus = {"step_id": s.at, "component_id": str(value["component_id"]), "field": str(value.get("field", ""))}
    else:
        raise GuidedError("不支援的操作")


def chat(flow: BaseFlow, subject_id: str, user: dict, text: str) -> Iterator[dict]:
    """行員打字發問 → 回答；不改目前步驟、不推進流程。"""
    s = open_session(flow, subject_id, user)
    s.say(text, s.at, who="staff")
    s.say(flow.answer(text, s.ctx), s.at)
    yield {"type": "state", "state": s.to_state()}
    yield {"type": "done"}
