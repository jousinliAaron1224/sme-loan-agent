"""對話 session 與待確認動作。全部存在記憶體（刻意不存檔：重啟或重置就清空）。"""
from __future__ import annotations

import threading
import uuid
from dataclasses import dataclass, field
from typing import Any

from ..llm.types import Message


@dataclass
class PendingAction:
    action_id: str
    call_id: str
    tool: str
    input: dict[str, Any]
    card: dict[str, Any]
    status: str = "pending"  # pending / approved / cancelled


@dataclass
class Session:
    session_id: str
    customer_id: str
    workflow_id: str = "retail_demo"   # F-19：流程 R／流程 B
    messages: list[Message] = field(default_factory=list)
    # 同一個 assistant 回覆裡的工具呼叫順序，以及已經有結果的 tool_result blocks
    call_order: list[str] = field(default_factory=list)
    results: dict[str, dict[str, Any]] = field(default_factory=dict)
    pending: list[PendingAction] = field(default_factory=list)
    # 這一輪（使用者送出問題到最後回覆，含確認後續跑）搜到的知識庫段落：引用 ID → 段落，給引用檢查用
    turn_passages: dict[str, dict[str, Any]] = field(default_factory=dict)
    # 流程 B 的建議書（app.wealth.proposal.Proposal）；其他流程是 None
    proposal: Any = None
    # F-94：目前操作的登入帳號（request.state.user，不含 pw）；工具寫稽核時用
    actor: Any = None
    doc_extractions: dict[str, Any] = field(default_factory=dict)   # F-31：file_id → 模型抽出的結果（確認前）
    external_holdings: list[dict[str, Any]] = field(default_factory=list)  # F-31：理專確認後的他行持有部位
    lock: threading.Lock = field(default_factory=threading.Lock)

    def pending_action(self, action_id: str) -> PendingAction | None:
        return next((p for p in self.pending if p.action_id == action_id and p.status == "pending"), None)


class SessionManager:
    def __init__(self) -> None:
        self._sessions: dict[str, Session] = {}
        self._lock = threading.Lock()

    def create(self, customer_id: str, workflow_id: str = "retail_demo") -> Session:
        session = Session(session_id=uuid.uuid4().hex, customer_id=customer_id, workflow_id=workflow_id)
        with self._lock:
            self._sessions[session.session_id] = session
        return session

    def get(self, session_id: str) -> Session | None:
        return self._sessions.get(session_id)

    def find_proposal(self, proposal_id: str) -> Session | None:
        """找出持有這份建議書的 session（F-24 API 用）。"""
        return next((s for s in list(self._sessions.values())
                     if s.proposal is not None and s.proposal.proposal_id == proposal_id), None)

    def proposals(self) -> list:
        """所有 session 裡的建議書（主管覆核清單用）。"""
        return [s.proposal for s in list(self._sessions.values()) if s.proposal is not None]

    def clear(self) -> None:
        with self._lock:
            self._sessions.clear()
