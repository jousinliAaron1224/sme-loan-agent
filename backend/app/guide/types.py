"""官網 AI 小幫手的介面約定（F-261～F-268；前端 web/src/other/types.ts 照同一份欄位）。

NDJSON 串流事件（POST /api/public/guide/chat，一行一個 JSON）：
  text_delta      {"type", "text"}                                  小幫手的話，一小段一小段送（前端接起來）
  choices         {"type", "question", "options": [str, 2～4 個]}   快速選項（問句本身已經用 text_delta 送過）
  feature_cards   {"type", "cards": [FeatureCard, 1～2 張], "summary"} 推薦卡；summary 是 F-265 帶著走的需求摘要
  emergency_card  {"type", "title", "sections": [{"rule_id", "title", "lines": [str]}], "rule_ids": [str], "lines": [str]}
                  緊急處理卡（程式產生，不經模型；一定是第一個事件）。lines＝全部段落去重後攤平
  handoff_form    {"type", "summary"}                               打開留言單並預填摘要（客戶按確認才送出）
  error           {"type", "message"}
  done            {"type", "status": "completed"|"error", "turn", "remaining_turns"}（turns_used／turns_left 是同值別名）
"""
from __future__ import annotations

from typing import Literal, TypedDict

Segment = Literal["personal", "business"]
FeatureStatus = Literal["available", "coming_soon"]
Page = Literal["home", "other", "personal", "business"]
HandoffStatus = Literal["pending", "contacted"]   # 待聯絡／已聯絡
ContactType = Literal["phone", "email"]

EVENT_TYPES = ("text_delta", "choices", "feature_cards", "emergency_card", "handoff_form", "error", "done")
TIME_SLOTS = ("平日白天", "平日晚上", "週末")
HANDOFF_STATUS_LABELS = {"pending": "待聯絡", "contacted": "已聯絡"}


class Feature(TypedDict):
    """data/public/feature_catalog.json 的一筆（7.1）。"""
    id: str
    name: str
    segment: Segment
    summary: str            # ≤ 30 字
    when_to_use: str
    keywords: list[str]
    route: str              # 官網 hash 路由，例如 #/business
    status: FeatureStatus


class Opener(TypedDict):
    """開場快速選項（6.2）：label 顯示在按鈕上，text 是點了之後送出的文字。"""
    label: str
    text: str


class CatalogOut(TypedDict):
    """GET /api/public/guide/catalog。"""
    assistant_name: str
    greeting: str
    features: list[Feature]
    openers: list[Opener]


class FeatureCard(TypedDict):
    id: str
    name: str
    segment: Segment
    summary: str
    reason: str             # 為什麼適合你（≤ 40 字）
    route: str
    status: FeatureStatus   # coming_soon：灰卡，按鈕改「留言給行員」


class HandoffIn(TypedDict, total=False):
    """POST /api/public/guide/handoffs 的 body。"""
    conversation_id: str
    name: str               # 稱呼 1～20 字
    contact_method: ContactType   # contact_type 是別名
    contact: str            # 電話 8～15 位數字（可含 -）或 Email
    time_slots: list[str]   # TIME_SLOTS 的子集，至少一個
    summary: str            # 需求摘要 1～300 字（會遮罩）
    confirmed: bool         # 一定要 true


class HandoffOut(TypedDict):
    id: str                 # GL-YYYYMMDD-NNN
    handoff_id: str         # 同 id
    status: HandoffStatus
    message: str


class Handoff(TypedDict):
    """留言單（data/runtime/guide_handoffs.jsonl 的 created 事件＋最新狀態；後台 F-274 用）。"""
    handoff_id: str
    created_at: str
    name: str
    contact_type: ContactType
    contact: str
    time_slots: list[str]
    summary: str
    conversation_id: str
    status: HandoffStatus
    status_label: str
