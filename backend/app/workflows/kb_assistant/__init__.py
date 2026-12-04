"""知識庫助理（F-243，README 21.4）：行員用問的，Agent 自己查文件、把最相關的文件調出來顯示在右邊，回答附出處。

工具只有兩個：search_bank_docs（沿用）、open_bank_doc（F-244）。所有登入角色都能用（權限在 auth/roles.py 放行）。
提示詞在 prompts.py；mock 劇本在 llm/providers/mock_kb_assistant.py（F-249）。
"""
from __future__ import annotations

from .. import Workflow
from .prompts import system_prompt

TOOLS = ("search_bank_docs", "open_bank_doc")

WORKFLOW = Workflow(
    workflow_id="kb_assistant",
    name="知識庫助理",
    description="行員用問的：Agent 查知識庫、把最相關的文件調出來標亮那一段，回答每句附出處",
    user_role="staff",
    tools=TOOLS,
    system_prompt=system_prompt,
    samples=("高齡客戶推介基金要注意什麼？", "企業授信 3,000 萬要誰核決？", "KYC 到期要怎麼處理？",
             "廣告可以寫保證獲利嗎？"),
    max_steps=10,  # 最多搜 4 次＋打開文件＋回答，留一點餘裕
)
