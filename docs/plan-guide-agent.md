# 計畫：官網「其他」與 AI 小幫手（F-260～F-279）

來源：[docs/changes/README變更_20261204_其他與AI小幫手.md](changes/README變更_20261204_其他與AI小幫手.md)。跟 UI／UX 調整同時做（那份動 `frontend/`）。

- 編號：F-260～F-279、T-HN-144 起；**鐵律順延成 33～34**（UI／UX 那份先用了 32）。（最後照 UI／UX 第四份的編號總表：鐵律 **33、36**，測試 **T-HN-190～200**）
- 介面約定：後端子代理 G1 定義 `backend/app/guide/types.py`（照變更文件第 7、8 節），前端子代理 G2 照變更文件同樣的欄位寫 `web/src/other/types.ts`；主代理合併時對齊。
- 子代理 G1 後端：`data/public/*`、`backend/app/guide/`、`backend/app/api_guide.py`、`backend/app/llm/providers/mock_guide.py`、`backend/app/config.py`（只加小幫手設定）、`.env.example`（只加 `GUIDE_*`）、測試；不改 `main.py`、`mock_provider.py`（回報要加的，主代理接）。
- 子代理 G2 官網前端：`web/src/other/`、首頁第三張卡、導覽、路由表；企業端只加讀 `guide_handoff` 的摘要條元件。
- F-274 後台頁（`#/guide-inbox`）等 UI／UX 調整合併後再做。
