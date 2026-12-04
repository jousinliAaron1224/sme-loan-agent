# 計畫：流程 C 法遵檢核 Agent（F-100～F-127）

來源：[docs/changes/README變更_20261204_法遵檢核Agent.md](changes/README變更_20261204_法遵檢核Agent.md)。先做完 P0（F-100～F-121），mock 五條劇本（CP-001、CP-002、CP-003、RF-01、RF-02）斷網跑通、全部測試通過、commit＋push＋部署，再做 P1。

## 0. 編號對照

直接接在現有編號之後，**不用改編**：F-100～F-127（現有到 F-96）、T-HN-071～091（現有到 T-HN-070）、鐵律 20～22（現有到 19）、規則 R-CP01～R-CP15（新前綴）、README 新第 15 節。

## 1. 判斷（記進 PROGRESS「整合時的判斷」）

- 變更文件說同時收到 `研究紀錄_法遵檢核Agent_20261204.md`，但 repo 裡沒有這個檔；`docs/research/` 先不建，研究紀錄的出處改寫在知識庫文件結尾的「出處」行與 PROGRESS。
- 一個模組對應兩個流程（C1 `compliance_review`、C2 `reg_change`）：`roles.py` 新增 `MODULE_WORKFLOWS_EXTRA`，`workflows_for()` 一起列出，`ensure_workflow()` 照舊。
- 角色：`compliance_officer`（法遵專員，視角 advisor＝審查人）、`compliance_head`（法遵主管，視角 supervisor＝核決人）；`COMPLIANCE_ROLES`（法遵 API）、`COMPLIANCE_SIGN_ROLES`（簽署與通報單確認，鐵律 20）。示範帳號 CP01 吳法遵、CP02 許主管。
- 「送主管核決」與「產生通報單」走確認卡（`requires_confirmation`），但**誰能按確認**要在後端檢查角色：`/api/actions/{id}` 決定時，工具 `submit_opinion`／`create_notice` 的 handler 用 `ctx.session.actor` 檢查是不是 `COMPLIANCE_SIGN_ROLES`，不是就回錯誤（T-HN-080 要 403：`/api/actions` 在執行前先檢查，回 403）。
- 首頁海報新 key（`review_queue_cp`、`reg_updates`、`opinion_pending`）寫在 `home.py`（子代理 ③）。
- 導覽列只有一層，直接加「法遵檢核」。

## 2. 第 0 步（主代理，已做）

角色表、示範帳號、前端角色與模組、路由 `#/compliance`、導覽、首頁功能入口、`App.tsx` 掛 `CompliancePage`（進過就保持掛載）；介面約定 `backend/app/compliance/types.py`（dataclass＋② 要提供的函式簽名＋串流事件格式）、`frontend/src/compliance/types.ts`、`frontend/src/api.ts` 的 `cp*` 函式、`CompliancePage` 空殼。

## 3. 平行子代理（各自 worktree，只改自己那欄的檔案）

| 子代理 | 負責 | 只能改 |
|---|---|---|
| ① 資料與知識庫 | F-101、F-102；T-HN-072（擷取部分）、075、091 | `data/compliance/**`、`data/kb/` 新增 9 份、`data/kb_golden.jsonl`（只加）、`scripts/make_compliance_samples.py`、`backend/requirements-dev.txt`（只加）、`backend/tests/test_compliance_data.py` |
| ② 規則與文件處理 | F-103～F-106、F-108 複檢、F-109 結論、F-111 版本差異；T-HN-073、074、077、078、079、081（程式部分） | `backend/app/compliance/`（`store.py`、`rules.py`、`extract.py`、`products.py`、`opinion.py`；`types.py` 只加）、`backend/requirements.txt`（只加 `pypdf`）、`backend/tests/test_compliance_rules.py`、`test_compliance_engine.py` |
| ③ Agent、工具、API、劇本 | F-100、F-107、F-110、F-112～F-116、F-119 後端、F-120、首頁海報；T-HN-071、076、080、082～090 | `backend/app/tools/` 新工具檔、`backend/app/workflows/compliance_review.py`、`reg_change.py`、`workflows/__init__.py`（只加兩個 import）、`backend/app/api_compliance.py`、`backend/app/llm/providers/mock_compliance.py`、`mock_provider.py`（只加分派）、`backend/app/home.py`（只加海報與待辦）、`backend/tests/test_compliance_flow.py` |
| ④ 前端 | F-117～F-119 | `frontend/src/compliance/**`（`types.ts` 只加）、`frontend/package.json`／`package-lock.json`（只加 `pdfjs-dist`） |

## 4. 合併（主代理）

② → ① → ③ → ④；`main.py` 加 `api_compliance` 的 `include_router`、`/api/reset` 重置法遵 store；跑 `run_checks.sh`、`npm run build`、`check_architecture.py`；Playwright 跑手動驗收；commit＋push＋部署；最後更新 README（第 0～8 節、新第 15 節）、PROGRESS、ARCHITECTURE、demo 腳本。
