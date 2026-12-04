# 計畫：流程 D 行銷企劃 Agent（F-130～F-148）

來源：[docs/changes/README變更_20261204_行銷企劃Agent.md](changes/README變更_20261204_行銷企劃Agent.md)。先做完 P0、mock 劇本斷網跑通、全部測試通過、commit＋push＋部署，再做 P1。

## 0. 編號對照

直接接在現有編號之後，不用改編：F-130～F-159、T-HN-092～105、鐵律 23～24、R-MK01 起、README 新第 16 節。

## 1. 判斷（記進 PROGRESS「整合時的判斷」）

- 研究紀錄檔（`研究紀錄_行銷企劃Agent_20261204.md`）沒有放進 repo；`docs/research/` 先不建。
- 導覽列目前只有一層（介面改版待決定的兩層導覽還沒做），直接加一個項目。
- 共用的接點檔（`roles.py`、`demo_accounts.json`、前端角色／路由／導覽／首頁功能入口、`App.tsx`）主代理在第 0 步改好；`main.py`（include_router、重置）、`workflows/__init__.py`、`mock_provider.py` 的分派、`home.py` 的海報由主代理合併時接。
- 送法遵用流程 C 的 `POST /api/compliance/reviews`（F-122 改 P0）。流程 C 還在合併中：先照 C 的介面約定（`backend/app/compliance/types.py`、`api.ts` 的 `cpCreate`）寫，C 不在時 mock 回固定結果。

## 2. 第 0 步（主代理，已做）

角色與示範帳號（`roles.py`、`data/auth/demo_accounts.json`）、前端角色、模組、路由、導覽、首頁功能入口、`App.tsx` 掛模組頁（進過就保持掛載）與空殼頁面。

## 3. 平行子代理（各自 worktree，只改自己那欄的檔案）

| 子代理 | 負責 | 只能改 |
|---|---|---|
| D1 後端引擎（資料＋規則與計算；變更文件的 ①＋② 合併） | F-131～F-135、R-MK 規則；T-HN-093～098 | `data/marketing/*`、`scripts/generate_marketing_data.py`、`backend/app/marketing/`（含 `types.py`）、對應測試 |
| D2 Agent、工具、API、劇本 | F-130、F-136～F-141、F-143；T-HN-092、099～105 | `backend/app/tools/` 新工具、`backend/app/workflows/marketing_campaign.py`、`backend/app/api_marketing.py`、`backend/app/llm/providers/mock_marketing.py`、對應測試 |
| D3 前端 | F-142、B 的活動標籤 | `frontend/src/marketing/*`、`frontend/src/components/WealthClientList.tsx`（只加標籤與結果選單） |

後端與前端同時做：API 路徑照變更文件的 API 表；回應欄位由後端子代理在 `types.py` 定義、前端子代理在 `types.ts` 定義，雙方都在回報列出，主代理合併時對齊。

## 4. 合併（主代理）

後端引擎 → Agent／API → 前端；`main.py` 加 router 與重置、`workflows/__init__.py`、`mock_provider.py` 分派、`home.py` 海報；全部檢查、瀏覽器走 demo 腳本、commit＋push＋部署；最後更新 README、PROGRESS、ARCHITECTURE。
