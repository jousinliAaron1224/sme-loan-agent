# 計畫：後台改成引導式工作頁（F-280～F-319）

來源：[docs/changes/README變更_20261204_後台改成引導式工作頁.md](changes/README變更_20261204_後台改成引導式工作頁.md)。14:19 開工，15:30 還沒好的模組不切換（維持舊畫面＋F-280～F-284 共用清理）。

- 編號：F-280～F-319、T-HN-155 起；鐵律文件寫 34～35，但 AI 小幫手已順延用了 33～34，所以本份順延成 **35～36**（記進 PROGRESS）。（最後照 UI／UX 第三、四份的編號總表回到鐵律 **34～35**、測試 **T-HN-155～163**）
- 第 0 步交給子代理 S0：F-280、F-281、介面約定（`backend/app/guided/types.py`、`frontend/src/guided/types.ts`）、`labels.py`、`mock_guided.py` 各模組段落骨架、共用步驟引擎與前端共用元件（F-282～F-284，元件從 `web/src/business/` 複製）。
- S0 完成後同時開 4 個模組子代理（為了趕時間，不等 ①② 完成才開 ③④）；合併仍照 ① 財管 → ② 授信 → ③ 行銷＋法遵 → ④ 投研＋客服。
- 每合併一個：`bash scripts/run_checks.sh`、兩個前端 `npm run build`，通過才 push＋部署。
