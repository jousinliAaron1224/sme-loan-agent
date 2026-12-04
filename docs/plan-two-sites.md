# 計畫：官網與後台分站（F-220～F-232）

來源：[docs/changes/README變更_20261204_官網與後台分站.md](changes/README變更_20261204_官網與後台分站.md)。在團隊 repo（`jousinliAaron1224/sme-loan-agent`，預設分支 `sme-loan-agent`）上做。

## 0. 實際路徑（第 0 步確認）

- 企業端程式：前端 `frontend/src/partner/`（入口 `CustomerApp`，樣式限縮 `.partner-root`），後端 `backend/app/partner/`（`/api/partner/*`），資料 `data/partner/`。
- 組員 repo 原本的前端就是對外網站（企業貸款客戶端），已照抄成 `frontend/src/partner/`；所以官網 `web/` 以它為企業端的基礎（搬進 `web/src/business/`），不另起爐灶。後台 `frontend/` 不再保留企業端。
- 編號直接接續：F-220～F-232、T-HN-133～139、鐵律 30～31，README 新第 20 節。

## 1. 子代理（各自 worktree，只改自己那欄）

| 子代理 | 負責 | 只能改 |
|---|---|---|
| ① 後台搬家 | F-220、F-228 後台部分：`base: '/staff/'`、寫死 `/` 的網址、F-210 入口頁停用（未登入 → `#/login`）、`#/customer` 停用並轉到 `/#/business`、刪掉 `frontend/src/partner/` 與 `shell/CustomerRoute.tsx`、頁尾或選單加「前往官方網站」 | `frontend/**` |
| ② 官網前端 | F-221～F-225、F-228 官網部分：新 `web/`（Vite＋React＋TS，同版本、不加套件）、首頁分流、外框、`#/business`（企業端從 `frontend/src/partner/` 複製到 `web/src/business/`，`.partner-root` → `.business-root`）、`#/personal` 骨架、舊網址轉址 | `web/**` |
| ③ 伺服器與建置 | F-226、F-227、F-229、F-230：掛載 `/staff`、`/`；`config.py` 的 `staff_static_dir`、`web_static_dir`；`PUBLIC_PREFIXES` 白名單；`Dockerfile` 兩個 node 階段；T-HN-133～137、139 | `backend/app/main.py`（只改掛載）、`backend/app/config.py`、`backend/app/auth/deps.py`、`Dockerfile`、`compose.yaml`（若需要）、`backend/tests/` 新測試、`scripts/run_checks.sh` |

合併順序：③ → ① → ②；docker 本機手動驗收 1～3 → commit＋push → 部署 → 伺服器驗收 → README、PROGRESS、ARCHITECTURE。
