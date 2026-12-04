# 計畫：介面改版（紅白、logo）＋登入與帳號＋首頁與模組頁（F-80～F-96）

來源：[docs/changes/README變更_20261204_介面改版與登入.md](changes/README變更_20261204_介面改版與登入.md)。12/4 17:30 交件，**P0（F-80～F-91）優先**，P1（F-92～F-96）看時間。

## 0. 編號對照

變更文件的編號直接接在現有編號之後，**不需要改編**：F-80～F-96（現有到 F-76）、T-HN-058～070（現有到 T-HN-057）、鐵律 17～19（現有到 16）。

## 1. 判斷（記進 PROGRESS「整合時的判斷」）

- **`<audio>` 不能帶 `Authorization` 標頭**：面談錄音播放用 `GET /api/uploads/{id}`。只有這一支 GET 另外接受 `?access_token=<token>`（前端 `withToken(url)`）；T-HN-058 照樣要求沒帶 token 回 401。
- **錯誤回應格式**：`HTTPException(status, detail={"detail": 中文訊息, "code": ..., "retry_after"?: 秒})`，FastAPI 會包成 `{"detail": {...}}`；前端 `api.ts` 的 `json()` 兩種格式都吃（`ApiError.message/code/retryAfter`）。舊 API 的 `detail` 字串照舊。
- **伺服器的 `data/runtime/` 沒有 volume**：重建容器帳號回預設（變更文件第 14 節待決定），demo 期間接受。
- 產品名改「金融 AI 工作台」：前端標題、頁籤、logo；後端提示詞裡的「行員 AI 工作台」不動（Agent 行為不變，mock 劇本不受影響）。

## 2. 第 0 步（主代理，已做）

1. F-80：`styles.css` 換色票（`--err` 改指向 `--block`，BLOCK 深酒紅＋白字膠囊；通過／AWS 燈改 `--ok` 綠，跟品牌紅分開）；`frontend/public/logo.svg`、`favicon.svg`；`index.html` 標題與 favicon。
2. 介面約定：`backend/app/auth/roles.py`（`ROLES`、`ROLE_MODULES`、`MODULE_WORKFLOW`、`ROLE_VIEW`、`ROLE_POSTERS`、`WEALTH_REVIEW_ROLES`、`CREDIT_DECISION_ROLES`）、`frontend/src/auth/types.ts`、`frontend/src/api.ts`（`getToken/setToken/authFetch/withToken/ApiError`＋帳號與首頁 API 簽名、401 發 `auth:expired`）、`frontend/src/router.ts`（`ROUTES`、`parseHash`、`href`、`navigate`、`useRoute`）。

## 3. 平行子代理（各自 worktree，只改自己那欄的檔案）

| 子代理 | 負責 | 只能改 |
|---|---|---|
| ① 後端帳號 | F-82～F-85、F-88 後端；T-HN-058～068 | `backend/app/auth/*`（roles.py 只加）、`backend/app/api_auth.py`、`backend/app/main.py`（只加 include_router、驗證依賴、session／覆核權限檢查）、`backend/app/api_credit.py`（只加審查部決定的權限檢查）、`backend/app/api_cloud.py`（只加 `access_token`）、`backend/tests/conftest.py`、`backend/tests/test_auth_*.py`、`data/auth/demo_accounts.json`、`.env.example` |
| ② 後端首頁 | F-89 `GET /api/home`；T-HN-069、070 | `backend/app/home.py`、`backend/app/api_home.py`、`backend/tests/test_home.py` |
| ③ 前端登入與帳號 | F-86～F-88 畫面 | `frontend/src/auth/*`（types.ts 只加）、`frontend/src/auth/auth.css` |
| ④ 前端外框與首頁 | F-81、F-89 畫面、F-90 | `frontend/src/shell/*`、`frontend/src/WorkbenchPage.tsx`、`frontend/src/App.tsx`、`frontend/src/components/CustomerBar.tsx`、`frontend/src/main.tsx` |

## 4. 合併（主代理）

1. ① → ② → ③ → ④；`main.py` 加 `api_home` 的 `include_router`。
2. `bash scripts/run_checks.sh`、`npm run build`、`check_architecture.py` 全過。
3. docker＋Playwright 跑手動驗收 1～7，commit＋push → 部署 → T-HN-007 → 確認伺服器能登入。
4. 最後更新 README（第 0、2～8 節、新第 14 節）、PROGRESS、ARCHITECTURE。

## 5. 風險

- 全站驗證會讓既有 299 個測試全部 401 → `conftest.py` 的 `client` 自動用管理員登入（變更文件第 13 節）。
- 子代理 ④ 搬 `App.tsx` 最容易弄壞 demo：要求文字一字不刪、工作台功能不變，合併後用 Playwright 跑一次王建民與 CR-001。
