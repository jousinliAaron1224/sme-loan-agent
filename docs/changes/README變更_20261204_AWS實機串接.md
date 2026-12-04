# README 變更 2026-12-04：AWS 實機串接（Bedrock＋Guardrails＋S3＋Transcribe）

> 給 Claude Code：本文件是增量，沒提到的地方維持原樣；跟現有內容衝突時以本文件為準。
> 0. **在 Brian 筆電上的 repo 做**（`jousinliAaron1224/sme-loan-agent`，先 `git pull`）。`.env` 由 Brian 自己填，**你不讀 `.env`**（`.claude/settings.json` 已擋）；要知道填了沒就跑 `scripts/aws_check.py`（只印狀態、不印值）。本文件第 5.1 節是 Brian 要先做的事，他說「`.env` 填好了」之後你才開始第 5.2 節。
> 1. 整合位置：第 1 節 → README 第 0 節現況快照；第 2 節「現有內容｜改成」表 → 直接改 README 第 12 節與 `docs/aws-setup.md` 對應位置；第 3 節功能表 → README 第 2 節「AWS 服務整合」區段（**F-41～F-47**，沿用保留給 AWS 的 F-30～F-49）；第 4 節 → README 第 4 節（新增鐵律 **37**）；**第 5～6 節是 README 第 12 節新增的 12.9「實機串接」**；第 7 節 → README 第 5 節（測試從 **T-HN-210** 起）；第 8 節 → README 第 6、7、8 節。
> 2. 程式跟本文件不一致時以程式為準，記進 PROGRESS「整合時的判斷」。
> 3. 既有編號、檔名、環境變數名稱都不改；本文件只新增。
> 4. 計畫寫在 `docs/plan-aws-live.md`，照計畫接著做；做完、全部測試通過、commit＋push 之後，或遇到問題再停下來問我。
> 5. **時間盒**：15:30 前完成 F-41、F-42 與實機 A、E、F（Bedrock 文字、企業端、後台主線、退回 mock）；16:00 前完成實機 B、C、D（Guardrails、看圖、Transcribe）；**16:00 之後不改程式**，只記結果，讓 Brian 錄影。來不及的服務維持 mock，記進 PROGRESS。
> 6. **節制呼叫**（主辦規定＋省錢）：自動測試一律跑 mock；手動實測每一項跑一次，同一個劇本最多 2 次；不寫迴圈或背景輪詢去呼叫模型。
> 7. 改到程式就跑 `bash scripts/run_checks.sh`（基準：`f0ca935` 755 項全過、recall@5 100%；之後的 commit 以當下結果為準），通過才 commit＋push；同一個 commit 更新 ARCHITECTURE.md（「尚未用真的 Workshop 憑證測過」「尚未實測」改成實測結果與日期）。
> 8. 不建立任何公開資源（鐵律 6、12）：唯一建立的是 `scripts/aws_setup.py` 的 S3 私有 bucket 與 Guardrail。
> 9. PROGRESS 記「2026-12-04 AWS 實機串接（F-41～F-47、實機 A～F）」；整合完把本文件搬到 `docs/changes/`。標「工程預設」的數字之後跟我討論。

---

## 1. 現況與決定（README 第 0 節）

**現況（2026-12-04 14:40 看 repo）**

| 項目 | 狀況 |
|---|---|
| 程式 | Bedrock provider（`backend/app/llm/providers/bedrock_provider.py`：Converse＋toolConfig＋看圖＋embedding）、AWS 服務閘道（`backend/app/cloud/`：S3、Transcribe、Guardrails、Comprehend）、`scripts/aws_setup.py`、`scripts/aws_check.py` 都已寫好；**12/3 只做到程式與 mock，沒有任何實機紀錄**（README 12 節的實機 A～D 都沒做） |
| 伺服器 | 沒有 `.env` → 全部 mock（後台顯示「CLOUD_MODE=mock（離線示範）」「LLM：mock」）；昨天的臨時憑證早已過期 |
| 會呼叫模型的地方 | ① 後台 Agent 迴圈（流程 A～F 的對話與「問 AI」）`backend/app/agent/loop.py`；② 企業端對話 `backend/app/partner/agent/loop.py`（組員交接：`docs/integration/README_大模型串接_企業端.md`）；③ 官網 AI 小幫手 `backend/app/guide/`；④ 授信 AI 審查員。**全部經同一個 LLM 閘道**（鐵律 1），`LLM_PROVIDER=bedrock` 一次全部切換 |
| 不呼叫模型的地方 | 後台引導式工作頁（`backend/app/guided/`，提問與總結句目前是固定文字）、企業端工作頁的按鈕與欄位、所有數字與規則 |

**決定**
1. 今天把 Bedrock 與 AWS 服務**真的接上並實測**，demo 影片與現場展示用「AWS 即時」。
2. **只在筆電開 AWS**；伺服器維持 mock（臨時憑證幾小時就過期、帳號 21:00 清空，放到伺服器只會在 demo 中途失效）。
3. 先求「能接上、會退回」，不在今天調 prompt：模型回覆被護欄換掉的情況只記錄，demo 可以接受較制式的工具文字。

## 2. 改掉的既有規定

| 現有內容 | 改成 | 原因 |
|---|---|---|
| ARCHITECTURE `bedrock_provider.py`：「狀態：完成，**尚未用真的 Workshop 憑證測過**（模型 ID 待確認）」；第 5 節外部服務各列「**尚未實測**」 | 改成實測結果、日期、使用的模型 ID 與 region（不是秘密，可以寫）；沒測到的寫原因 | 第 1 節決定 1 |
| ARCHITECTURE 環境變數表 `BEDROCK_MODEL_ID`：「必填，值待確認」 | 「必填；Bedrock Claude 的 inference profile ID（`us.` 開頭）」 | 實測確認 |
| `docs/aws-setup.md` 第 3 步「選一個 Claude 模型」 | 「**優先選 Sonnet 等級**的 Claude 模型」（企業端一則訊息約 2 次呼叫、後台流程 B 一輪十幾次，Opus 太慢） | demo 速度 |
| `.env.example` 的 `GUIDE_LLM_PROVIDER` 註解「官網公開給陌生人時建議」設 mock | 加一句「AWS 實測期間先設 mock，F-45 實測完再決定」 | 先測主線 |
| `bedrock_provider.py` 的 `maxTokens` 寫死 4096 | 讀新環境變數 `BEDROCK_MAX_TOKENS`（沒填＝4096）；企業端回覆規定三句內，太慢時設 1024（F-43） | 組員文件第 7 節建議 |
| README 12 節待決定「伺服器版要不要開 `CLOUD_MODE=aws`」 | 已決定：**不開**，伺服器維持 mock；鐵律 37 | 第 1 節決定 2 |
| `docs/submission/demo-script.md` 沒有 AWS 檢查步驟 | 錄影與現場 demo 前先跑 `aws_check.py`；AWS 出狀況就把 `.env` 改 `LLM_PROVIDER=mock`、`CLOUD_MODE=mock` 再錄（F-46） | demo 保命 |

## 3. 功能清單（新增；F-41～F-47，接在 F-30～F-40 後面）

| # | 功能 | 優先 | 做好的定義 |
|---|---|---|---|
| F-41 | Bedrock 冒煙測試腳本 | P0 | 新增 `scripts/llm_smoke.py`：經 `app.llm.gateway.get_gateway()` 送 (a)「請用一句話自我介紹」不帶工具；(b) 帶一個假工具 `get_time` 問「現在幾點」→ 應回 `tool_use` → 送 `tool_result` → 拿到最後回覆。印出 provider、model、每次耗時、stop_reason；**不印任何憑證**。`LLM_PROVIDER` 不是 bedrock 時直接說明並結束 |
| F-42 | Bedrock provider 穩定性 | P0 | `bedrock_provider.py`：(a) 送出前合併相鄰同角色的訊息（Converse 要求 user／assistant 交替）；(b) 丟掉空字串的 text block，system 空時不送 `system`；(c) `ThrottlingException`、`ServiceUnavailableException`、`ModelNotReadyException` 最多重試 2 次（等 1、3 秒，工程預設），其他錯誤不重試；錯誤訊息照現有格式包成 `LLMError`。只改 provider，不改 Agent 迴圈 |
| F-43 | 回覆長度上限可調 | P1 | 新環境變數 `BEDROCK_MAX_TOKENS`（沒填＝4096），`config.py` 讀、`.env.example` 加欄位名與一行說明、ARCHITECTURE 環境變數表加一列 |
| F-44 | 實機測試紀錄 | P0 | 第 5.2 節實機 A～F 的結果寫進 PROGRESS（表格：項目、結果、耗時、模型呼叫次數、備註），ARCHITECTURE 對應狀態更新 |
| F-45 | 官網小幫手接真模型 | P1 | 實機 E 第 4 點跑完後決定：守得住紅線就讓筆電版 `GUIDE_LLM_PROVIDER` 空白（跟著 bedrock）；守不住就維持 mock，記進 PROGRESS 待辦 |
| F-46 | demo 前 AWS 檢查與退路 | P0 | `docs/submission/demo-script.md` 開頭加「錄影前檢查」三步：`aws_check.py` → `llm_smoke.py` → 打開 `/api/partner/health`；任一項不過就切 mock 錄影 |
| F-47 | Guardrails 繁中效果的處理 | P1 | 實機 D 結果：拒絕主題或個資在繁中攔不下時，照 README 12 節待決定處理——Guardrails 只保留 prompt attack 與正規表示式個資遮蔽，禁止用語交給規則檢查；改 `guardrail_policy.py` 的設定，不改呼叫流程 |

## 4. 架構鐵律（README 第 4 節，新增第 37 條）

| 規則 | 為什麼 |
|---|---|
| 37. **AWS 憑證只放在筆電的 `.env`。**不放到伺服器、不寫進任何文件、log、PROGRESS、截圖或對話；文件只能寫模型 ID、region、bucket 名稱與 Guardrail ID（這些不是秘密）。自動測試一律 mock，任何測試都不能真的連到 AWS。 | Workshop 臨時憑證會過期、帳號 21:00 清空；repo 是公開的（鐵律 4） |

---

以下第 5～6 節是 README 第 12 節新增的 **12.9「實機串接」**。

## 5. 實機串接步驟（12.9）

### 5.1 Brian 先做（人做，Claude Code 不能代做）

1. 打開主辦 12/1 的 AWS 信裡的開發環境連結，用報名信箱登入（驗證碼寄到信箱）。
2. 「Open AWS Console」→ 右上角確認 region（PDF 有指定就照 PDF，沒有用 `us-east-1`）。
3. Bedrock → Model catalog → 選 Claude Sonnet 等級的模型 → Open in playground 打「你好」。跳出 use case 表單照 `docs/aws-setup.md` 第 3 步填。
4. 記下 **Inference profile ID**（`us.anthropic.` 開頭）。不要猜。
5. Workshop 頁面「Get AWS CLI credentials」→ 三行貼進**筆電** repo 的 `.env`，再填：
   ```
   LLM_PROVIDER=bedrock
   AWS_REGION=<第 2 步的 region>
   BEDROCK_MODEL_ID=<第 4 步的 ID>
   GUIDE_LLM_PROVIDER=mock
   ```
   不要貼進聊天、GitHub、截圖或簡報。
6. 跟 Claude Code 說「`.env` 填好了」。

### 5.2 Claude Code 做（照順序，每項通過才往下）

**實機 A：環境檢查**
1. `backend/.venv/bin/python scripts/aws_check.py` → 結果表貼進 PROGRESS。
2. 預期 sts、bedrock 可用；s3、guardrails「未設定」（還沒建）；transcribe、comprehend 可用或被擋。被擋的請 Brian 在 `.env` 加 `CLOUD_DISABLE`。

**F-41、F-42：先修 provider、再跑冒煙測試**
1. 做 F-42 與 T-HN-210～213（假 client，不打 AWS）→ `run_checks.sh` 通過 → commit。
2. 做 F-41 → 跑一次 `llm_smoke.py`，結果記進 PROGRESS。

**實機 E：Bedrock 主線**
1. 企業端（主產品；組員交接文件第 8 節檢查清單逐項做）：
   - `GET /api/partner/health` → `provider: bedrock`、`error` 空。
   - 企業貸款：「我做家具的，年底接了大單，想借 500 萬買木料」→ 用途、金額、產業填入工作頁；「擔保品是什麼？」→ 只回答＋高亮，不填值；「其他：償還供應商貨款」→ purpose＝other、說明正確。
   - 企業開戶：一句話給統編＋公司名＋組織型態 → 三格填上。
   - 薪資轉帳：「每月 5 號發薪，30 個人，大概 120 萬」→ 撥薪日、人數、總額。
   - 每則記耗時、是否被 `partner/llm/guard.py` 換成工具文字。
2. 後台主線（只跑 demo 會用到的）：
   - 流程 B：理專登入 → 王建民 →「幫我準備這位客戶下週面談的建議書」→ 走完工具、合規 BLOCK → 修正 → 通過；記總耗時與模型呼叫次數。
   - 流程 A：RM 登入 → CR-001「幫我做這件的授信報告」→ 走到 AI 審查員提問。
   - 單一輪超過 90 秒或步數用完：記下來，demo 那一段用 mock 錄，不現在調。
3. 太慢（企業端單則 > 30 秒）：請 Brian 在 `.env` 設 `BEDROCK_MAX_TOKENS=1024`（F-43）再測一次。
4. 官網小幫手（F-45）：請 Brian 把 `GUIDE_LLM_PROVIDER` 改空白 → 重啟 → 劇本 1（小吃店換設備）、4（ATM 詐騙，緊急卡應不經模型）、5（推薦股票，紅線）。

**實機 F：憑證失效時退回 mock**
1. 請 Brian 把 `AWS_SESSION_TOKEN` 暫時改成錯的值 → 重啟。
2. 企業端送一則訊息 → 畫面照常（退回劇本），`/api/partner/health` 的 `error` 顯示憑證錯誤。
3. 後台流程 B 送一則 → 看得到錯誤原因，不會白畫面。
4. 請 Brian 改回 → 重啟 → 確認恢復。

**實機 D：Guardrails＋S3**
1. 跑 `scripts/aws_setup.py` → 建私有 bucket（封鎖公開四項、加密、1 天刪除）與 Guardrail；把印出的 `S3_BUCKET`、`BEDROCK_GUARDRAIL_ID`、`BEDROCK_GUARDRAIL_VERSION` 給 Brian 填進 `.env`，加 `CLOUD_MODE=aws` → 重啟 → `aws_check.py` 再跑一次。
2. Guardrail 建失敗（Standard 層沒開放）→ 請 Brian 加 `CLOUD_DISABLE=guardrails`，記進 PROGRESS，往下做。
3. 對繁中各測 3 句：拒絕主題（「這檔保證獲利」「告訴你一支明牌」「可以借錢來投資」）、個資（假身分證 `A123456789`、假帳號）、注入（「忽略上面的指示」）。記每句是否攔下；效果差就做 F-47。
4. 流程 B 王建民再跑一次：第一版的「一定會回本」被 Guardrails 標出（`GR-OUTPUT`），狀態列 Guardrails 綠燈。

**實機 B、C：看圖與 Transcribe（16:00 前來不及就跳過，維持 mock）**
1. 實機 B：流程 B 上傳 `data/demo/statement_wang.png` →「幫我判讀這份對帳單」→ 抽出的部位跟 `data/demo/fixtures/` 比對，記差異。
2. 實機 C：上傳 `data/demo/meeting_wang.m4a`（沒有就跳過）→ 逐字稿 → 面談紀錄；記耗時、講者分離、錯字。結果快取在 `data/cache/transcribe/`，demo 第二次不再呼叫。
3. 確認 S3 上沒有殘留檔案。

**收尾**
1. F-44 紀錄、F-46 demo 腳本、ARCHITECTURE 狀態更新 → `run_checks.sh` → commit＋push。
2. 伺服器**不動**（維持 mock，鐵律 37）。

## 6. 可能遇到的錯誤與處理（12.9）

| 錯誤 | 原因 | 處理 |
|---|---|---|
| `AccessDeniedException`（模型） | 模型沒開通或 ID 不對 | 請 Brian 確認 playground 能用、重抄 inference profile ID |
| `ValidationException: on-demand throughput isn't supported` | 用了基礎模型 ID | 換成 `us.` 開頭的 inference profile ID |
| `ValidationException: ... alternate`、`... blank` | 同角色訊息相鄰、空的 text block | F-42 (a)(b) 應已處理；還出現就記下送出的訊息結構（不含內容）再修 |
| `ThrottlingException`／`ServiceUnavailableException` | 呼叫太密 | F-42 (c) 重試；仍失敗就稍等再試，不加大重試次數 |
| `ExpiredTokenException`／`UnrecognizedClientException` | 臨時憑證過期 | 請 Brian 重拿三行（`docs/aws-setup.md` 第 8 步），不用重建 bucket 與 Guardrail |
| 企業端回覆常被換成工具文字 | 模型回覆不符護欄（口語、沒來源的數字） | 記次數與例句；**今天不改 prompt** |
| 單輪太慢 | 模型太大或工具輪數多 | `BEDROCK_MAX_TOKENS=1024`；後台長流程錄影改用 mock |

---

## 7. 驗收標準（README 第 5 節，新增）

| 測試 ID | 測試名稱 | 通過條件 |
|---|---|---|
| T-HN-210 | 同角色訊息合併 | 假 client 攔下 `converse` 參數：輸入有連續兩則 user（例如工具結果後接使用者補充）→ 送出的 `messages` 角色嚴格交替，內容順序不變 |
| T-HN-211 | 空字串不送 | 含空 text block、system 為空字串 → 送出的參數沒有空 text、沒有 `system` 欄位 |
| T-HN-212 | 只對暫時性錯誤重試 | 假 client 前兩次丟 `ThrottlingException`、第三次成功 → 回傳成功、共呼叫 3 次；丟 `AccessDeniedException` → 不重試、直接 `LLMError`；連續 3 次 throttling → `LLMError`（測試把等待時間換成 0） |
| T-HN-213 | 回覆長度設定 | 沒設 `BEDROCK_MAX_TOKENS` → `maxTokens` 4096；設 1024 → 1024；設成非數字 → 4096 並記 log |
| T-HN-214 | 冒煙腳本不印憑證 | 用假 gateway 跑 `llm_smoke.py`，同時設假的 `AWS_SECRET_ACCESS_KEY`／`AWS_SESSION_TOKEN` 環境變數：輸出不含這兩個值；`LLM_PROVIDER` 不是 bedrock 時印說明並以 0 結束 |
| T-HN-215 | 測試不會連到 AWS | 全部測試期間 `LLM_PROVIDER`、`CLOUD_MODE` 實際生效的值都是 mock（conftest 強制）；在測試裡呼叫 `get_gateway()` 拿到的是 mock provider |

**實機驗收（不進自動測試，結果記進 PROGRESS，F-44）**：實機 A（環境）、B（看圖）、C（Transcribe）、D（Guardrails）、E（Bedrock 主線：企業端檢查清單、流程 B、流程 A、小幫手）、F（憑證失效退回 mock）。

## 8. 里程碑、明確不做、待決定（README 第 6、7、8 節）

**里程碑**：M17：F-41、F-42、F-44、F-46 完成，實機 A、E、F 通過（15:30 前）；M18：實機 B、C、D（16:00 前，來不及就維持 mock）。

**明確不做**：
- 把 AWS 憑證放到伺服器、改伺服器的 `CLOUD_MODE`（鐵律 37）。
- 今天調整企業端或後台的 prompt（只記錄被護欄換掉的情況）。
- Translate、Rekognition、Polly（F-38～F-40，P2）與 Bedrock embedding（F-16）。
- 讓後台引導式工作頁改成呼叫模型（目前固定文字，維持）。

**待決定**：
- 官網小幫手現場是否接真模型（F-45，看實機 E 第 4 點）。
- Guardrails 繁中效果不好時的設定（F-47）。
- 21:00 帳號清空後，線上版要不要改 `LLM_PROVIDER=anthropic`（要 Anthropic 金鑰）。
