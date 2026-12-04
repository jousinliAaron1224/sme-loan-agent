"""客服品質的記憶體 store：讀 data/service_qa/，保存每通的品檢狀態（重置 Demo 回到初始）。

- 資料夾預設 data/service_qa，可用環境變數 SERVICE_QA_DATA_DIR 改。
- 禁用語主清單讀 data/wealth/policy.json 的 banned_phrases（README 18.2），再加 policy_qa.json 的口語補充。
- 逐字稿原文只留在這裡給規則引擎用（R-QA06）；`segments()` 回的是遮罩後的段落。
"""
from __future__ import annotations

import json
import os
import threading
from pathlib import Path
from typing import Any

from ..config import REPO_ROOT
from .masking import mask_text
from .rules import QAError, role_of
from .types import CallQA, Segment


def data_dir() -> Path:
    value = os.getenv("SERVICE_QA_DATA_DIR", "")
    return Path(value) if value.strip() else REPO_ROOT / "data" / "service_qa"


def _read(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _items(raw: Any) -> list[dict]:
    return raw["items"] if isinstance(raw, dict) else list(raw)


class ServiceQAStore:
    def __init__(self, root: Path | None = None):
        self.root = root or data_dir()
        self.lock = threading.RLock()
        self.batch_lock = threading.Lock()
        self.reset()

    # ---------------------------------------------------------------- 載入
    def reset(self) -> None:
        with self.lock:
            self.agents = {a["agent_id"]: a for a in _items(_read(self.root / "agents.json"))}
            calls_raw = _read(self.root / "calls.json")
            self.as_of = calls_raw.get("as_of", "") if isinstance(calls_raw, dict) else ""
            self.scorecard = _read(self.root / "scorecard.json")
            self.policy = _read(self.root / "policy_qa.json")
            self.banned_phrases = self._banned()
            self._meta: dict[str, dict] = {}
            self._raw: dict[str, list[dict]] = {}
            self._roles: dict[str, dict[str, str]] = {}
            self._senti_fx: dict[str, list[dict]] = {}
            self._calls: dict[str, CallQA] = {}
            for c in _items(calls_raw):
                cid = c["call_id"]
                tr = _read(self.root / c["transcript"])["result"]
                self._raw[cid] = [dict(s) for s in tr["segments"]]
                self._roles[cid] = dict(tr.get("speaker_roles_hint") or {"spk_0": "客服", "spk_1": "客戶"})
                sf = self.root / c.get("sentiment", "")
                self._senti_fx[cid] = _read(sf)["result"]["items"] if c.get("sentiment") and sf.is_file() else []
                agent = self.agents.get(c["agent_id"], {})
                meta = {**c, "agent_name": agent.get("name", c["agent_id"]), "employee_no": agent.get("employee_no", ""),
                        "topic": c.get("call_type", "")}
                self._meta[cid] = meta
                self._calls[cid] = self.fresh_call(cid)
            self.batch: dict[str, Any] = {"ran_at": "", "ran_by": "", "status": "idle"}
            self.chat_session_id = ""
            self._seq: dict[str, int] = {}

    def _banned(self) -> list[str]:
        master: list[str] = []
        try:
            master = list(_read(REPO_ROOT / "data" / "wealth" / "policy.json").get("banned_phrases") or [])
        except (OSError, ValueError):
            pass  # 主清單讀不到時至少用口語補充（demo 穩定優先）
        return list(dict.fromkeys(master + list(self.policy.get("banned_phrases_extra") or [])))

    def fresh_call(self, call_id: str) -> CallQA:
        m = self._meta[call_id]
        return CallQA(call_id=call_id, agent_id=m["agent_id"], agent_name=m["agent_name"],
                      employee_no=m["employee_no"], topic=m["topic"], started_at=m.get("started_at", ""),
                      duration=float(m.get("duration") or (self._raw[call_id][-1]["end"] if self._raw[call_id] else 0)),
                      customer_name=m.get("customer_name", ""))

    # ---------------------------------------------------------------- 讀
    def call_ids(self) -> list[str]:
        return list(self._calls)

    def calls(self) -> list[CallQA]:
        return list(self._calls.values())

    def call(self, call_id: str) -> CallQA:
        cid = str(call_id or "").strip().upper()
        if cid not in self._calls:
            raise QAError(f"沒有這通通話：{call_id}（今天的通話是 {'、'.join(self._calls)}）")
        return self._calls[cid]

    def meta(self, call_id: str) -> dict:
        return dict(self._meta[self.call(call_id).call_id])

    def roles(self, call_id: str) -> dict[str, str]:
        return dict(self._roles[self.call(call_id).call_id])

    def raw_segments(self, call_id: str) -> list[dict]:
        """原文（只給規則引擎；不要回給 API 或模型）。"""
        return [dict(s) for s in self._raw[self.call(call_id).call_id]]

    def masked_dicts(self, call_id: str) -> list[dict]:
        return [{**s, "text": mask_text(s["text"])} for s in self.raw_segments(call_id)]

    def segments(self, call_id: str) -> list[Segment]:
        roles = self.roles(call_id)
        return [Segment(seg_id=i, speaker=s["speaker"], role=role_of(s, roles), start=float(s["start"]),
                        end=float(s["end"]), text=mask_text(s["text"])) for i, s in enumerate(self.raw_segments(call_id))]

    def sentiment_fixture(self, call_id: str) -> list[dict]:
        return [dict(x) for x in self._senti_fx[self.call(call_id).call_id]]

    def next_id(self, prefix: str, call_id: str) -> str:
        key = f"{prefix}{call_id}"
        with self.lock:
            self._seq[key] = self._seq.get(key, 0) + 1
            return f"{prefix}-{call_id.replace('-', '')}-{self._seq[key]:02d}"


_store: ServiceQAStore | None = None
_store_lock = threading.Lock()


def get_store() -> ServiceQAStore:
    global _store
    with _store_lock:
        if _store is None:
            _store = ServiceQAStore()
        return _store


def reset_store() -> None:
    """POST /api/reset 用：回到 data/service_qa/ 的初始狀態。"""
    get_store().reset()
