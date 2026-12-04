# PROGRESS

## 2026-12-04
- 建立專案資料夾與骨架；從舊專案複製 data/credit、data/kb、templates、參考程式。寫好建置指引與示範方案目錄。
- Step 0：git init、FastAPI＋Vite、Docker（3400）、LLM 閘道（mock／bedrock／anthropic）。
- Step 1：引擎（方案比對、信保試算、文件清單與期別、交叉比對、額度試算、5P、體檢）＋單元測試；主角定為 CR-001（`docs/demo-script.md`）。
- Step 2：企業主端 F-01～F-08（F-08 帶入授信申請書）。
- Step 3：行員端 F-20～F-27（F-25 訊息、F-26 紀錄、F-27 內規問答都有基本版）。
- Step 4：徵信報告、補件通知書、授信申請書、信用保證申請書、同一關係人資料表，可列印；方案與文件代碼可點。
- Step 5：Bedrock 程式接好（用假 client 測過格式），**還沒打過真的模型**：沒有憑證。
- 版控：本專案是 `banking-agent-hackathon` repo 的孤兒分支 `sme-loan-agent`（與 `main` 沒有共同歷史），`sme-loan-agent/` 這個資料夾就是它的 worktree。**兩個分支不要互相 merge。**
- 收到變更「人機互動三大核心」（F-40～F-42，P0），尚未實作。

## 整合時的判斷
- 放款檔沒有從舊專案帶過來：本行短借＝財報短期借款－聯徵他行短借。
- 齊件（不缺、不過期）且做過體檢才能送出；退回補件的重點放在交叉比對要的補充資料（S01–S11，`data/products/supplements.json`），D01–D10 一樣可以勾。
- 內規 KB-CR-08：週轉金超過試算需求 150% 不得送審 → 「核准送審」會擋，並提供「調整申請金額」補件項目（建議到 120%）。
- 公平原則：不問、不用年齡。SME-03 的 45 歲以下只列為條件，並排在資格已確定的方案後面。
- 企業主同意查詢聯徵（體檢那一步）之前，行員看不到聯徵、交叉比對、5P。
- 燈號：≥70 綠、≥50 黃；單一項目低於三成最多黃、一成以下紅（工程預設）。
- demo 的「今天」固定為 2026-12-04（`backend/app/config.py`），401 應備期別才不會隨日期變。
- 示範檔沒有真的解析；表單預填來自 `data/credit/`。
- 模型輸出要過檢查（禁用語、數字要有來源），不過就用程式產生的文字；模型連不上自動改用 mock。
- no etra note：`ai_disclaimer` 長句不放，改用固定徽章「AI 協助產生・行員覆核」。
- `documents_plain.json` 新增欄位 `group`、`prefill`、`ask`、`freshness`。

## 還沒做
- 用真的 Bedrock 跑一次主線（需要 `.env` 的憑證與 `BEDROCK_MODEL_ID`）。
- 推到 GitHub：遠端 `brianlin142/banking-agent-hackathon` 是公開的，本機登入帳號只有讀取權限，還沒推。
- F-09 婉拒後改善計畫（P2）；真的上傳解析（P1）。
- 錄影備案。

## 待確認
- 核心原則「no etra note」的確切意思（指引第 0 節目前是假設）。
