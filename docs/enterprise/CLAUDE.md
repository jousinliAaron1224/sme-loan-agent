> 組員（企業端）原本 repo 根目錄的 `CLAUDE.md`，2026-12-04 合併進主 repo 時整份保留在這裡。程式已搬到 `backend/app/partner/`、`frontend/src/partner/`、`data/partner/`；文中的路徑（`backend/app/engine/`、`data/products/` 等）對應到 partner 底下。

# CLAUDE.md：給 Claude Code 的工作規則

專案：ai-banking-partner（原名 sme-loan-agent，資料夾改名見 `docs/changes/變更_20261204_專案改名與多模組.md`）。網站名稱「華南 AI 金融夥伴」。華南銀行黑客松「AI Banking Agents」賽道。

這是一個多模組的銀行 AI Agent，之後會有個人理財、各類銀行服務。**目前唯一的模組是「企業貸款」（`sme-loan`）**：幫不懂銀行的中小企業主走完申貸（選方案、備文件、送件前體檢），送出後看得到進度。**行員端與銀行內部不做**（`docs/changes/變更_20261204_只做客戶端.md`），銀行端之後接朋友的專案（`docs/整合介面_銀行端.md`）。共用的東西（LLM 閘道、Agent 迴圈、出處檢視、進度軸、工作頁、稽核）不要寫死成貸款專用（指引 6.2）。

**規格在 [docs/指引_20261204_AI金融夥伴.md](docs/指引_20261204_AI金融夥伴.md)，開工前先讀完。**

0. 文字撰寫規範（指引 7.1）：客戶看得到的文字一律專業、簡潔、不口語化；稱「您／貴公司」；術語用「名詞（簡短說明）」；金額用萬元、差異附百分比；燈號只有綠燈・正常／黃燈・待確認。Agent 系統提示與 mock 文字都照這套規範。
1. 核心原則：**no etra note**（Chris 原話；解讀見指引第 0 節）。畫面上每段字都要是答案或動作，多餘的註記一律拿掉。UI 有疑問時以「少一段字」為準。
2. 貸款准駁永遠由人決定：不做核貸按鈕、不做准駁預測；輸出不可出現 `data/credit/policy_credit.json` 的 `banned_phrases`。
3. 數字只由程式算（`backend/app/engine/`），LLM 只解釋；方案條件只讀 `data/products/products.json`，不可讓 LLM 編。
4. LLM 只能從 `backend/app/llm/gateway.py` 呼叫；`LLM_PROVIDER` 沒填 = mock，必須能離線跑完 demo 主線。
5. 寫入動作（送出、由 Agent 發起的改金額、預約回電）要確認並寫稽核日誌。
6. 只用模擬資料；不放金鑰（`.env` 不進 git，`.env.example` 只放欄位名）；不放其他銀行名稱、logo、表單編號。
7. `reference/` 是舊專案的程式片段，只供參考：不要 import，要用就複製邏輯改寫。不要改上一層資料夾（舊專案）的任何檔案。
8. 收到新的變更文件（`docs/changes/變更_YYYYMMDD_主題.md`）：整合進指引 → 更新 PROGRESS.md → 實作。做完不知道下一步、或遇到問題才停下來問。
9. 進度記在 PROGRESS.md（做了什麼、整合時的判斷、還沒做的）。
10. 競賽環境（指引 6.1）：模型優先用 Bedrock（`LLM_PROVIDER=bedrock`），mock 保留；AWS 環境 2026-12-04 21:00 關閉且不保留任何東西，程式以本機 repo 為主、勤 commit 並推私有 GitHub 備份；測試不打真的模型、呼叫要節制；任何雲端資源都不可公開存取，不用就關。
11. 時間很緊：交件 2026-12-04 17:30。取捨時優先讓 demo 主線穩定跑完；16:30 凍結功能。

## 常用指令

- 本機跑：`docker compose up --build -d` → http://localhost:3400/#/customer
- 測試：`cd backend && uv venv -p 3.12 .venv && uv pip install -p .venv/bin/python -r requirements-dev.txt && .venv/bin/python -m pytest -q`
- 前端開發：`cd frontend && npm i && npm run dev`（5174，API 轉 3400）
- 重置 demo：`curl -X POST localhost:3400/api/demo/reset`
- 目前用哪個模型：`curl localhost:3400/api/health`
- 重新產生憑證圖（改了 data/credit 或 products.json 就要跑）：`cd backend && .venv/bin/python ../scripts/make_source_docs.py`
- demo 走法：`docs/demo-script.md`
