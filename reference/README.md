> **12/4 合併進主 repo 後**：`old-backend/` 與 `old-frontend-styles.css` 是從「金融 AI 工作台」複製來的舊版片段，原版就在同一個 repo（`backend/app/llm/`、`backend/app/kb/`、`backend/app/credit/`、`backend/app/agent/loop.py`、`frontend/src/styles.css`），已刪除這份複本，要參考直接看原版。下表保留作為對照。

# reference：舊專案程式片段（只供參考）

從舊專案「金融 AI 工作台」複製來的程式，邏輯已驗證過，可以抄來改寫。**不要直接 import**：它們依賴舊專案的 `app.credit.store`、`app.config` 等模組。

| 路徑 | 內容 | 新專案可用在 |
|---|---|---|
| `old-backend/llm/` | LLM 閘道（mock／anthropic／bedrock provider） | `backend/app/llm/` |
| `old-backend/kb/` | 知識庫載入、切塊、BM25＋向量 RRF 檢索、出處引用 | `backend/app/kb/`（出處與內規問答） |
| `old-backend/credit/crossval.py` | 401 vs 財報 vs 存摺交叉比對（門檻在 policy_credit.json 的 `crossval`） | 送件前體檢 F-05 |
| `old-backend/credit/scoring.py` | 5P 評分 | F-05、F-21 |
| `old-backend/credit/documents.py` | 文件齊備檢查（D01–D10） | F-04 |
| `old-backend/credit/financials.py`、`need.py` | 財務比率、週轉金需求 | 5P、方案額度 |
| `old-backend/credit/report.py` | 授信報告段落組裝 | 徵信報告初稿 F-22 |
| `old-backend/credit/masking.py` | 個資遮罩 | 全站 |
| `old-backend/credit/compliance.py` | 授信合規規則 | 行員端提示 |
| `old-backend/loop.py` | Agent 工具呼叫迴圈 | `backend/app/agent/` |
| `old-backend/config.py` | 設定讀取 | `backend/app/config.py` |
| `old-frontend-styles.css` | 舊前端樣式 | 可沿用部分 class |
