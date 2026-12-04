# 計畫：UI／UX 調整（F-240～F-249）

來源：[docs/changes/README變更_20261204_UIUX調整.md](changes/README變更_20261204_UIUX調整.md)。跟「其他與 AI 小幫手」同時做（那份只動 `web/` 與後端新模組）。

- 編號：F-240～F-249、T-HN-140～143、鐵律 32（小幫手那份原本也寫鐵律 32，順延成 33～34）。
- 子代理 U1 後端：`kb_assistant` workflow（`backend/app/workflows/kb_assistant/`）、工具 `open_bank_doc`、mock 劇本 `backend/app/llm/providers/mock_kb_assistant.py`、測試；不改 `workflows/__init__.py`、`mock_provider.py`、`roles.py`、`main.py`（回報要加的，主代理接）。
- 子代理 U2 後台前端：登入頁、首頁、頁尾、知識庫頁改對話式、Markdown 粗體、首頁搜尋框接助理、舊連結相容；只改 `frontend/**`。
- 合併：U1 → U2 → 主代理接線、測試、瀏覽器驗收、部署。

## 第二份（F-250～F-254，[docs/changes/README變更_20261204_UIUX調整_第二份.md](changes/README變更_20261204_UIUX調整_第二份.md)）

- 一個子代理做：官網首頁精簡（F-250～F-252，`web/`）、後台帳號管理精簡與姓名拿掉「（虛構）」（F-253～F-254，`frontend/src/auth/AdminUsersPage.tsx`、`data/auth/demo_accounts.json`、帳號檔一次性轉換）。測試從 T-HN-180 起。
- 編號：小幫手測試照本份第 1 點改成 T-HN-160～170（實作時是 161～170）；後台引導式工作頁的測試原本寫 T-HN-155 起，會跟 160～170 撞，改成 **T-HN-190 起**。

## 第三份（F-255～F-259、F-320，[docs/changes/README變更_20261204_UIUX調整_第三份.md](changes/README變更_20261204_UIUX調整_第三份.md)）

- 一個子代理做；跟引導式工作頁的模組子代理同時跑，不碰 `frontend/src/<模組>/guided.tsx`、`frontend/src/guided/`。
- **編號以第三份第 1 點的總表為準**：小幫手鐵律 36、37、測試 T-HN-190～200（目前程式是 T-HN-161～170，要改）；引導式工作頁鐵律 34～35、測試 T-HN-155～163。
- 交接文件（`docs/後台交接/README.md`）另一個子代理做：客戶送件進後台的案件收件匣。
