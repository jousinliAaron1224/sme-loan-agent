"""官網 AI 小幫手的工具（8.1）。只在小幫手的迴圈裡用，不登記到 app/tools/（後台 Agent 看不到）。"""
from __future__ import annotations

from ..llm.types import ToolSpec

TOOL_NAMES = ("list_features", "recommend_feature", "search_public_faq", "ask_choice", "offer_handoff")

TOOL_SPECS: list[ToolSpec] = [
    ToolSpec("list_features", "列出官網功能目錄（可依 segment 篩選：personal 個人、business 企業）。",
             {"type": "object", "properties": {"segment": {"type": "string", "enum": ["personal", "business"]}}}),
    ToolSpec("recommend_feature",
             "推薦 1～2 個功能給客戶（畫面顯示成卡片）。feature_ids 只能用功能目錄裡的 id；reasons 跟 feature_ids 一一對應，"
             "每個 ≤ 40 字；summary 是客戶需求摘要（≤ 80 字），會帶到目標頁面。",
             {"type": "object", "required": ["feature_ids", "summary"], "properties": {
                 "feature_ids": {"type": "array", "items": {"type": "string"}, "minItems": 1, "maxItems": 2},
                 "reasons": {"type": "array", "items": {"type": "string"}},
                 "reason": {"type": "string", "description": "只有一個理由時可以用這個"},
                 "summary": {"type": "string"}}}),
    ToolSpec("search_public_faq", "查官網公開常見問題，回前 3 則（只能照查到的內容回答，並附出處）。",
             {"type": "object", "required": ["query"], "properties": {"query": {"type": "string"}}}),
    ToolSpec("ask_choice", "問客戶一個問題，附 2～4 個快速選項按鈕。每段需求最多問 3 題。",
             {"type": "object", "required": ["question", "options"], "properties": {
                 "question": {"type": "string"},
                 "options": {"type": "array", "items": {"type": "string"}, "minItems": 2, "maxItems": 4}}}),
    ToolSpec("offer_handoff", "打開「留言給行員」表單並預填需求摘要；客戶自己按確認才會送出。",
             {"type": "object", "required": ["summary"], "properties": {"summary": {"type": "string"}}}),
]
