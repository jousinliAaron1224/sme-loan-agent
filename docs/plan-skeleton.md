# 計畫：骨架（F-01～F-07）與伺服器部署

> 對應：[初始化指令](初始化指令_20261203_華南黑客松_huanan-agent.md)（專案名已改為 `banking-agent-hackathon`）、README 第 2 節 P0 功能。
> 寫於 2026-12-03。完成狀況記在 [PROGRESS.md](../PROGRESS.md)。

## 目標

12/3 晚上前：筆電 `cp .env.example .env && docker compose up` 可開 `http://localhost:3300`，`LLM_PROVIDER=mock` 離線也能完整跑一輪「提問 → Agent 呼叫工具 → 確認卡 → 回覆」；同一套程式部署到 ballast-server 的 `127.0.0.1:3300`。

## 設計決定（工程預設，可再討論）

| 決定 | 選擇 | 原因 |
|---|---|---|
| 資料 | JSON 檔（`data/seed/`），程式啟動時載入記憶體；執行中的變動（轉帳）只在記憶體 | 資料量小、看得懂能手改；重啟或按「重置」就回到初始狀態，demo 可重複 |
| 前後端 | FastAPI 同時提供 `/api/*` 與前端 build 出來的靜態檔，只開一個 port | 鐵律：只開 3300 |
| 串流 | `POST /api/chat` 回 NDJSON 串流（每行一個事件） | 步驟面板要即時；比 WebSocket 簡單，fetch 就能讀 |
| 確認卡 | 需要確認的工具不執行，存成 pending action 並結束這一輪；使用者決定後 `POST /api/actions/{id}` 繼續同一個 Agent 迴圈 | 鐵律 3；取消時把「使用者取消」當工具結果回給模型，Agent 能接著處理 |
| Agent 迴圈 | 自己寫的手動迴圈（不用 SDK 的 tool runner） | 確認卡要跨 HTTP 請求暫停；三種 provider（bedrock／anthropic／mock）共用同一個迴圈 |
| 對話格式 | 內部用 Anthropic Messages 格式（content blocks）；Bedrock provider 轉成 Converse 格式 | 一種格式、三個轉接器 |
| Bedrock | boto3 `converse`（`bedrock-runtime`） | 照初始化指令；Workshop 帳號一定有 bedrock-runtime |
| LLM_PROVIDER 沒填 | 當作 `mock` | `.env.example` 只放欄位名稱，乾淨筆電照 Quickstart 也要能跑；正式 demo 在 `.env` 填 `bedrock` |
| 工具註冊 | `backend/app/tools/` 每個工具一個檔，模組內定義 `TOOL = Tool(...)`，registry 自動掃描 | F-03：新增工具只要加一個檔 |
| 測試 | pytest，函式名稱帶測試 ID（`test_T_HN_001_...`） | 對應 README 驗收標準 |

## 步驟

1. `git init`、搬初始化指令到 `docs/`、寫本計畫。
2. 後端：`backend/app/`（config、LLM 閘道＋三個 provider、工具註冊表＋4 個工具、資料 store、Agent 迴圈與 session、FastAPI 路由）。
3. 假資料：`scripts/generate_data.py`（固定種子）→ `data/seed/*.json`。
4. 前端：Vite＋React＋TS，左對話、右步驟面板、確認卡、示範客戶切換、重置按鈕。
5. 測試：T-HN-001～006、008 自動化；T-HN-007 用 `scripts/check_server_isolation.sh` 在伺服器跑。
6. Docker：多階段 Dockerfile（node build 前端 → python 執行），`compose.yaml` 專案名 `banking-agent-hackathon`，只綁 `127.0.0.1:${HOST_PORT:-3300}`。
7. 文件：README、PROGRESS、ARCHITECTURE、CLAUDE.md、`scripts/check_architecture.py`。
8. GitHub：`gh repo create banking-agent-hackathon --public`，推送前先跑金鑰檢查（T-HN-006）。
9. 伺服器：`scripts/deploy.sh`（在伺服器上跑：檢查 port → `git pull` → `docker compose up -d --build` → 健康檢查），筆電用 `scripts/deploy_remote.sh` 透過 ssh 觸發；部署後跑 T-HN-007。
10. 有時間再做 P1：F-08（重置／示範客戶，骨架已順手做）、F-09（`docs/submission/` 範本）。

## 風險

- 伺服器是 2015 iMac，第一次 build 映像檔（npm install＋pip）可能要幾分鐘。
- Bedrock 臨時憑證會過期 → 伺服器預設 mock；筆電 demo 前要重新拿憑證。
- Bedrock 模型 ID／region 未知 → 環境變數，【待確認】。
