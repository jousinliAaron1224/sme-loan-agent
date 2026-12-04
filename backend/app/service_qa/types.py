"""流程 F 客服品質的介面約定（README 第 18 節；欄位名對齊 frontend/src/service_qa/types.ts，只能「加」不能改名）。

狀態放在模組層級的記憶體 store（`service_qa/store.py`），按「重置 Demo」回到 `data/service_qa/` 的初始狀態。
API 回應一律用各 dataclass 的 `public()`（dict）；逐字稿、原句、輔導卡在存進來之前就已經遮罩（鐵律 27）。

──── 串流事件（POST /api/service-qa/batch/run、/calls/{id}/coaching/send；NDJSON 一行一個）────
{"type": "batch_start", "total": 6, "call_ids": [...]}
{"type": "qa_progress", "index": 1..6, "total": 6, "call_id": "QA-03",
 "step": "transcript"|"scorecard"|"sentiment"|"findings"|"score"|"coaching", "label": "讀逐字稿", "done": bool}
{"type": "finding_added", "call_id", "finding": QAFinding.public()}
{"type": "call_scored", "call": CallQA.summary(), "summary": 批次摘要}
{"type": "batch_done", "summary": 批次摘要}
{"type": "coaching_sent", "call_id", "coaching": CoachingCard.public()}
Agent 迴圈的事件（tool_call、tool_result、thought、message、error）照轉，多一個 "qa_call": "QA-03"；
最後一行 {"type": "done", "status": "completed"|"error"|"awaiting_confirmation"}。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

RULE_IDS = ("R-QA01", "R-QA02", "R-QA03", "R-QA04", "R-QA05", "R-QA06")
RULE_STATUS = ("pass", "fail", "suspect", "na")      # 通過／未通過／程式觸發待 AI 確認（不扣分）／不適用（算通過）
RISK_LEVELS = ("high", "medium", "low")
RISK_LABEL = {"high": "高", "medium": "中", "low": "低"}
QA_CATEGORIES = ("improper_sales", "unresolved", "attitude", "empathy", "other")
CATEGORY_LABEL = {"improper_sales": "不當推銷", "unresolved": "未解決", "attitude": "態度",
                  "empathy": "同理", "other": "其他"}
CALL_STATUS = ("pending", "running", "scored")
COACHING_STATUS = ("none", "draft", "sent")
STEPS = (("transcript", "讀逐字稿"), ("scorecard", "程式檢核"), ("sentiment", "情緒曲線"),
         ("findings", "AI 判讀"), ("score", "分數與風險"), ("coaching", "輔導卡"))


def mmss(seconds: float | None) -> str:
    if seconds is None:
        return ""
    s = int(seconds or 0)
    return f"{s // 60:02d}:{s % 60:02d}"


@dataclass
class Segment:
    seg_id: int                  # 逐字稿段落序號（0 起），情緒、規則、發現都用它對應
    speaker: str                 # spk_0／spk_1
    role: str                    # 客服／客戶
    start: float
    end: float
    text: str                    # 已遮罩

    def public(self) -> dict:
        return {"seg_id": self.seg_id, "speaker": self.speaker, "role": self.role, "start": self.start,
                "end": self.end, "time_label": mmss(self.start), "text": self.text}


@dataclass
class RuleResult:
    rule_id: str
    label: str                   # 開場、身分核對在先…
    weight: int
    status: str                  # RULE_STATUS
    score: int                   # 這一項得分（通過＝權重，未通過＝0）
    major: bool = False          # 重大缺失（R-QA02 沒通過）
    time: float | None = None    # 秒（點了捲到那一句）
    quote: str = ""              # 原句（已遮罩）
    phrase: str = ""             # 觸發的詞（標色用）
    message: str = ""            # 一句話
    checked_by: str = "program"  # program／program+ai
    seg_ids: list[int] = field(default_factory=list)
    confirmed_by: str | None = None   # R-QA05：AI 確認的發現 ID

    @property
    def passed(self) -> bool:
        return self.status != "fail"

    def public(self) -> dict:
        return {"rule_id": self.rule_id, "label": self.label, "weight": self.weight, "score": self.score,
                "passed": self.passed, "status": self.status, "major": self.major, "time": self.time,
                "time_label": mmss(self.time), "quote": self.quote, "phrase": self.phrase, "message": self.message,
                "checked_by": self.checked_by, "seg_ids": list(self.seg_ids), "confirmed_by": self.confirmed_by}


@dataclass
class QAFinding:
    finding_id: str              # QF-QA03-01
    call_id: str
    category: str                # QA_CATEGORIES
    seg_id: int
    time: float
    quote: str                   # 逐字稿裡真的有的原句（已遮罩；程式驗證過）
    message: str                 # 具體、對事不對人的一句話
    role: str = "客服"
    rule_id: str | None = None   # 確認了 R-QA05 時填
    affects: str = "none"        # score（確認 R-QA05）／risk（未解決）／none（只寫進輔導卡）
    source: str = "ai"
    created_at: str = ""

    def public(self) -> dict:
        return {"finding_id": self.finding_id, "call_id": self.call_id, "category": self.category,
                "category_label": CATEGORY_LABEL.get(self.category, self.category), "rule_id": self.rule_id,
                "seg_id": self.seg_id, "time": self.time, "time_label": mmss(self.time), "role": self.role,
                "quote": self.quote, "message": self.message, "affects": self.affects, "source": self.source,
                "created_at": self.created_at}


@dataclass
class CoachingItem:
    item_id: str                 # CI-QA02-01
    problem: str
    quote: str = ""
    time: float | None = None
    suggestion: str = ""         # 建議說法
    example: str = ""            # 範例句（可以直接講）
    rule_id: str | None = None
    category: str | None = None

    def public(self) -> dict:
        return {"item_id": self.item_id, "rule_id": self.rule_id, "category": self.category, "problem": self.problem,
                "quote": self.quote, "time": self.time, "time_label": mmss(self.time),
                "suggestion": self.suggestion, "example": self.example}


@dataclass
class CoachingCard:
    call_id: str
    agent_id: str
    agent_name: str
    status: str = "draft"        # draft／sent（沒有卡＝CallQA.coaching 是 None，summary 的 coaching_status＝none）
    items: list[CoachingItem] = field(default_factory=list)
    note: str = ""               # 給客服人員的一兩句話
    drafted_by: str = "ai"
    edited_by_human: bool = False
    updated_at: str = ""
    sent_at: str = ""
    sent_by: str = ""

    def public(self) -> dict:
        return {"call_id": self.call_id, "agent_id": self.agent_id, "agent_name": self.agent_name,
                "status": self.status, "items": [i.public() for i in self.items], "note": self.note,
                "drafted_by": self.drafted_by, "edited_by_human": self.edited_by_human, "updated_at": self.updated_at,
                "sent_at": self.sent_at, "sent_by": self.sent_by}


@dataclass
class Escalation:
    case_id: str                 # 流程 C 的審查案件 CP-0xx（C 不在時是 CP-MOCK-…）
    escalated_at: str
    by: str
    mock: bool = False
    title: str = ""
    seg_ids: list[int] = field(default_factory=list)
    excerpt: str = ""            # 送過去的那段逐字稿（已遮罩）

    def public(self) -> dict:
        return {"case_id": self.case_id, "escalated_at": self.escalated_at, "by": self.by, "mock": self.mock,
                "title": self.title, "seg_ids": list(self.seg_ids), "excerpt": self.excerpt,
                "source_workflow": "service_qa"}


@dataclass
class Sentiment:
    service: str                 # Comprehend
    mode: str                    # mock／aws
    points: list[dict] = field(default_factory=list)   # {seg_id, start, label, negative(負面分數 0～1), is_negative, value(-1～1)}
    fallback: str = ""

    @property
    def negative_count(self) -> int:
        return sum(1 for p in self.points if p.get("is_negative"))

    def public(self) -> dict:
        return {"service": self.service, "mode": self.mode, "points": [dict(p) for p in self.points],
                "negative_count": self.negative_count, "fallback": self.fallback}


@dataclass
class RiskDetail:
    level: str = "low"           # RISK_LEVELS
    reasons: list[str] = field(default_factory=list)
    negative_count: int = 0
    keywords: list[str] = field(default_factory=list)
    unresolved: bool = False
    conditions: int = 0

    def public(self) -> dict:
        return {"level": RISK_LABEL.get(self.level, self.level), "level_key": self.level, "reasons": list(self.reasons),
                "negative_count": self.negative_count, "keywords": list(self.keywords),
                "unresolved": self.unresolved, "conditions": self.conditions}


@dataclass
class CallQA:
    call_id: str                 # QA-01
    agent_id: str                # CS-01
    agent_name: str
    employee_no: str
    topic: str                   # 信用卡掛失…
    started_at: str
    duration: float              # 秒
    customer_name: str = ""
    status: str = "pending"      # CALL_STATUS
    score: int | None = None
    rules: list[RuleResult] = field(default_factory=list)
    findings: list[QAFinding] = field(default_factory=list)
    unverified: list[dict] = field(default_factory=list)   # {quote, message, error, category, time}
    sentiment: Sentiment | None = None
    risk: RiskDetail | None = None
    coaching: CoachingCard | None = None
    escalation: Escalation | None = None
    session_id: str = ""
    scored_at: str = ""

    def failed_rules(self) -> list[str]:
        return [r.rule_id for r in self.rules if r.status == "fail"]

    def summary(self) -> dict:
        """清單一列（QaCallSummary）。"""
        scored = self.status == "scored"
        return {"call_id": self.call_id, "agent_id": self.agent_id, "agent_name": self.agent_name,
                "employee_no": self.employee_no, "topic": self.topic, "started_at": self.started_at,
                "duration": self.duration, "duration_label": mmss(self.duration), "customer_name": self.customer_name,
                "status": self.status, "score": self.score if scored else None,
                "risk": RISK_LABEL.get(self.risk.level) if (scored and self.risk) else None,
                "failed_rules": self.failed_rules() if scored else [],
                "major_fail": any(r.major and r.status == "fail" for r in self.rules) if scored else False,
                "needs_callback": bool(scored and self.risk and self.risk.level == "high"),
                "has_misselling": any(r.rule_id == "R-QA05" and r.status == "fail" for r in self.rules),
                "coaching_status": self.coaching.status if self.coaching else "none",
                "escalation": self.escalation.public() if self.escalation else None,
                "finding_count": len(self.findings)}

    def public(self, segments: list[Segment]) -> dict:
        """明細（QaCallDetail）：summary 的全部欄位＋逐字稿（已遮罩）＋評分＋發現＋輔導卡。"""
        return {**self.summary(), "segments": [s.public() for s in segments],
                "sentiment": self.sentiment.public() if self.sentiment else None,
                "rules": [r.public() for r in self.rules], "findings": [f.public() for f in self.findings],
                "unverified": [dict(u) for u in self.unverified],
                "risk_detail": self.risk.public() if self.risk else None,
                "coaching": self.coaching.public() if self.coaching else
                {"call_id": self.call_id, "agent_id": self.agent_id, "agent_name": self.agent_name, "status": "none",
                 "items": [], "note": "", "drafted_by": "", "edited_by_human": False, "updated_at": "",
                 "sent_at": "", "sent_by": ""},
                "session_id": self.session_id, "scored_at": self.scored_at}


def as_public(obj: Any) -> Any:
    return obj.public() if hasattr(obj, "public") else obj
