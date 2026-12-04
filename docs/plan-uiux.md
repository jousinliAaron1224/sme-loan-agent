# 計畫：UI／UX 調整（F-240～F-249）

來源：[docs/changes/README變更_20261204_UIUX調整.md](changes/README變更_20261204_UIUX調整.md)。跟「其他與 AI 小幫手」同時做（那份只動 `web/` 與後端新模組）。

- 編號：F-240～F-249、T-HN-140～143、鐵律 32（小幫手那份原本也寫鐵律 32，順延成 33～34）。
- 子代理 U1 後端：`kb_assistant` workflow（`backend/app/workflows/kb_assistant/`）、工具 `open_bank_doc`、mock 劇本 `backend/app/llm/providers/mock_kb_assistant.py`、測試；不改 `workflows/__init__.py`、`mock_provider.py`、`roles.py`、`main.py`（回報要加的，主代理接）。
- 子代理 U2 後台前端：登入頁、首頁、頁尾、知識庫頁改對話式、Markdown 粗體、首頁搜尋框接助理、舊連結相容；只改 `frontend/**`。
- 合併：U1 → U2 → 主代理接線、測試、瀏覽器驗收、部署。
