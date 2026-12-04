# README 變更 2026-12-04：AWS 實機串接（第二份：實際設定與剩下要做的事）

> 給 Claude Code：本文件是增量，沒提到的地方維持原樣；跟現有內容衝突時以本文件為準。
> 0. 這是 AWS 實機串接的**第二份**。第一份（`docs/changes/README變更_20261204_AWS實機串接.md`）已整合進 README 12.9；本份只寫 Brian 在 AWS 上實際做了什麼、改掉的規定，以及還沒做完的實機步驟。寫這份時看的是 origin `a4aa5ab`（15:07）。
> 1. 第 2、3 節整合進 README 12.9（12.9.1、12.9.2 照第 3 節改；第 2 節的實際設定寫進 12.9.4 開頭）；第 5 節併進 README 第 7、8 節；`docs/aws-setup.md` 照第 3 節改。
> 2. 程式跟本文件不一致時，以程式為準，並記進 PROGRESS「整合時的判斷」。
> 3. 已經在用的編號、檔名、資料夾名都不改；本文件不新增功能編號（剩下的都是 F-44 實機紀錄與 F-45 的範圍），實機步驟沿用 A～F，只新增「實機 G」。
> 4. 計畫接在 `docs/plan-aws-live.md` 後面（加一節「第二份」），照第 4 節的順序做；做完或遇到問題再停下來問我。
> 5. 改到結構的地方，同步更新 ARCHITECTURE.md；整合完把本文件搬到 `docs/changes/`。
> 6. 在 PROGRESS 記錄「2026-12-04 AWS 實機串接第二份：us-west-2＋Opus 5.5、實機 A～G 結果」。
> 7. 標「工程預設」或「推論」的地方之後要跟我討論。
> 8. `.env` 已經填好，**你不讀 `.env`**，要知道狀態就跑 `scripts/aws_check.py`。需要改 `.env` 時，告訴我要改哪一行、改成什麼。

---

## 1. 現況（15:07 看 repo `a4aa5ab` 的結果）

| 項目 | 狀況 |
|---|---|
| 程式（F-41、F-42、F-43、F-46） | **已完成**：`scripts/llm_smoke.py`；`bedrock_provider.py` 合併同角色訊息、丟空 text、system 空時不送、暫時性錯誤重試 2 次、`BEDROCK_MAX_TOKENS`；`docs/submission/demo-script.md` 開頭有錄影前三項檢查；測試 T-HN-210～213 |
| 模型呼叫的出口 | 後台 Agent、企業端（`backend/app/partner/llm/gateway.py` 轉接主閘道）、官網小幫手（`GUIDE_LLM_PROVIDER` 空白時跟主閘道）、授信 AI 審查員**全部經 `app.llm.gateway`**，切 `LLM_PROVIDER=bedrock` 就全部換 |
| 不呼叫模型 | 後台引導式工作頁的提問與總結句（`backend/app/guided/texts.py`、`mock_guided.py`，README 第 23 節），不論 `LLM_PROVIDER` 是什麼 |
| **還沒做** | 實機 A～F 都還沒跑；README 12.9.4「實測結果」是空的；ARCHITECTURE `bedrock_provider.py` 寫「**尚未用真的 Workshop 憑證測過**（模型 ID 待確認）」、第 5 節 S3／Transcribe／Guardrails／Comprehend 寫「**尚未實測**」 |
| 文件不一致 | PROGRESS「2026-12-04 AWS 實機串接」寫 F-42／F-43、F-41／F-46「進行中」，但程式和 ARCHITECTURE 都已完成 → 改成「完成」並附 commit |
| 示範素材 | `data/demo/statement_wang.png` 有；**`data/demo/meeting_wang.m4a` 沒有**（實機 C 需要，見第 4 節） |

## 2. Brian 已經做完的事（14:50～15:05）

| 項目 | 結果 |
|---|---|
| Workshop 登入 | 完成（報名信箱 OTP）。活動頁顯示 **Accessible Regions：us-east-1、us-west-2**；「Open AWS console」預設開在 **us-west-2** |
| Region | **us-west-2（美國俄勒岡）** |
| 模型 | **Claude Opus 5.5**。Console 模型面板上的基礎模型 ID 是 `anthropic.claude-opus-5-5`，推論路由選「地理」 |
| `BEDROCK_MODEL_ID` | `us.anthropic.claude-opus-5-5`。**這是推論**：基礎 ID 加上地理路由的 `us.` 前綴，不是從 Inference profile 頁照抄的。以 `llm_smoke.py` 結果為準；出現 `ValidationException` 或 `AccessDenied` 就照 README 12.9.3 處理，並請 Brian 到 Cross-region inference 頁照抄 |
| Playground 實測 | Opus 5.5 寫「授信風險摘要（300 字）」：輸入 46 token、輸出 1,053 token、**13,472 ms**，繁中品質可用。沒有跳出 use case 表單 |
| `.env` | 已填三個憑證、`AWS_REGION=us-west-2`、`LLM_PROVIDER=bedrock`、`BEDROCK_MODEL_ID=us.anthropic.claude-opus-5-5`、`GUIDE_LLM_PROVIDER=mock`；**還沒加** `CLOUD_MODE`、`S3_BUCKET`、Guardrail 兩項 |
| 其他可用的 Claude（同帳號、同 region 的模型目錄） | Fable 5.2／5.1／5、Opus 5／4.8／4.7／4.6、Sonnet 5.5／5／4.6、Haiku 5.5。今天只用 Opus 5.5（主辦規定「只啟用專案需要的模型」） |

## 3. 改掉的既有規定

| 現有內容 | 改成 | 原因 |
|---|---|---|
| README 12.9.1 第 2 步、`docs/aws-setup.md` 第 2 節：「PDF 有指定就照 PDF，沒有就用 `us-east-1`」 | 「看 Workshop 活動頁的 **Accessible Regions**（我們這場是 us-east-1、us-west-2）；**用 us-west-2**，也就是 Console 預設開的那個」 | 實際畫面 |
| README 12.9 改掉規定表、12.9.1 第 3 步、`docs/aws-setup.md` 第 3 節：「**優先選 Sonnet 等級**……Opus 太慢」 | 「用 **Claude Opus 5.5**（`us.anthropic.claude-opus-5-5`）。Brian 決定品質優先，Demo 影片可以剪掉等待的部分。**不要自己換成 Sonnet**；要換由 Brian 決定」 | Brian 決定 |
| README 12.9.2 實機 E 第 2 點：「單一輪超過 90 秒或步數用完：記下來，demo 那一段用 mock 錄」 | 「**慢不算失敗**，照常記耗時。只有出錯或步數用完（`MAX_STEPS`）才記成失敗；失敗的那段 demo 用 mock 錄」 | 影片可剪 |
| README 12.9.2 實機 E 第 3 點：企業端單則 > 30 秒就設 `BEDROCK_MAX_TOKENS=1024` | 維持，但補一句：`BEDROCK_MAX_TOKENS` 是**全域**的，後台也吃同一個值。設 1024 之後要再跑一次流程 B，確認長段落沒被截斷（`stop_reason=max_tokens`）；被截斷就改回 4096（沒填） | Opus 輸出較長（推論）；企業端與後台共用一個 provider |
| README 第 6 節 M17「15:30 前」、M18「16:00 前，來不及就維持 mock」；12.9.2「16:00 前來不及就跳過」 | 拿掉時間盒。**唯一的硬限制：Workshop 環境 12/4 21:00 關閉**，帳號內資源全部清除 | Brian 決定 |
| README 12.9.3 `ExpiredTokenException` 那列 | 補一句：「**現場 Demo（17:30）前**，不管有沒有過期，都請 Brian 先重拿一次三行，覆蓋 `.env` 再重啟」 | 臨時憑證效期幾小時（推論），避免 demo 中途過期 |

## 4. 剩下要做的事（照順序；每項做完記進 PROGRESS，最後一起寫進 README 12.9.4）

> 共用規定沿用 README 12.9：手動實測每項跑一次就好，同一個劇本不重跑超過 2 次；自動測試一律 mock；不建立公開資源；憑證不進任何文件或 log。

### 4.0 先整理

1. `git pull`。
2. PROGRESS 的「進行中」改成完成（第 1 節「文件不一致」）。

### 4.1 實機 A：環境檢查

1. `backend/.venv/bin/python scripts/aws_check.py` → 結果表（服務、狀態，不含值）貼進 PROGRESS。
2. 預期 sts、bedrock 可用；s3、guardrails「未設定」；transcribe、comprehend 可用或被擋。被擋的告訴 Brian 在 `.env` 加 `CLOUD_DISABLE=<服務>`。

### 4.2 冒煙測試（F-41 實跑）

1. `backend/.venv/bin/python scripts/llm_smoke.py` 跑一次。三次呼叫都成功、最後一行「結果：通過」，才往下做。
2. 失敗時照 12.9.3。最可能是模型 ID（第 2 節的推論），請 Brian 照抄 Inference profile ID。

### 4.3 實機 E：Bedrock 主線（README 12.9.2 實機 E，內容不變）

1. 重啟筆電上的服務（`docker compose up --build -d` 或本機開發指令）→ `GET /api/partner/health` 要回 `provider: bedrock`、`model: us.anthropic.claude-opus-5-5`、`error` 空。
2. 企業端：企業貸款（含「擔保品是什麼？」「其他：償還供應商貨款」）、企業開戶、薪資轉帳。每則記耗時、有沒有被 `partner/llm/guard.py` 換成工具文字。
3. 後台：流程 B 王建民、流程 A CR-001，各跑一次。記總耗時、模型呼叫次數、有沒有用完步數。
4. 官網小幫手（F-45）：請 Brian 把 `GUIDE_LLM_PROVIDER=mock` 改成空白（整行保留、等號後面清空）→ 重啟 → 劇本 1、4、5。守得住就維持空白；守不住就請 Brian 改回 `mock`，記進 PROGRESS 待辦。

### 4.4 實機 F：憑證失效時退回 mock（內容不變）

請 Brian 暫時把 `AWS_SESSION_TOKEN` 改錯 → 重啟 → 企業端照常（退回劇本）、`/api/partner/health` 的 `error` 有原因、後台流程 B 看得到錯誤、不會白畫面 → 請 Brian 改回 → 重啟 → 確認恢復。

### 4.5 實機 D：S3＋Guardrails（內容不變；region 是 us-west-2）

1. `backend/.venv/bin/python scripts/aws_setup.py`。bucket 建在 us-west-2（程式非 us-east-1 時會帶 `LocationConstraint`）；Guardrail 的跨區 profile 用 `us.`（`guardrail_policy.cross_region_profile()`）。
2. 把印出的 `S3_BUCKET`、`BEDROCK_GUARDRAIL_ID`、`BEDROCK_GUARDRAIL_VERSION` 告訴 Brian，請他加進 `.env`，再加一行 `CLOUD_MODE=aws` → 重啟 → `aws_check.py` 再跑一次。
3. Guardrail 建不起來 → 請 Brian 加 `CLOUD_DISABLE=guardrails`，記原因，往下做。
4. 繁中 3 類各測（拒絕主題、假個資、注入）；效果差就做 F-47。
5. 流程 B 王建民再跑一次：第一版「一定會回本」要被標 `GR-OUTPUT`，狀態燈 Guardrails 綠燈。

### 4.6 實機 B：Bedrock 看圖（Opus 5.5）

流程 B 上傳 `data/demo/statement_wang.png` →「幫我判讀這份對帳單」→ 核對卡的部位跟 `data/demo/fixtures/statement_wang.json` 比對，記差異與耗時。

### 4.7 實機 C：Transcribe（需要錄音檔）

1. repo 裡**沒有** `data/demo/meeting_wang.m4a`。請 Brian 照 `docs/submission/meeting-script.md` 用手機錄 1～2 分鐘兩人對話（全部用劇本裡的虛構內容，**不講真實姓名、身分證、帳號**），存成 `data/demo/meeting_wang.m4a`。
2. 有檔案就跑：流程 B 上傳 → 逐字稿 → 面談紀錄。記耗時、講者分離、錯字。結果會快取在 `data/cache/transcribe/`。
3. 錄音檔要不要進 git：**待決定**（第 5 節）。決定前先不 commit，ARCHITECTURE「不在 git 的東西」列一行。
4. 沒有錄音就跳過，維持 fixture，記進 PROGRESS。

### 4.8 實機 G：Comprehend 情緒（新增；P1）

實機 C 有逐字稿之後，面談紀錄卡要出現「客戶負面情緒段落」（`cloud/sentiment.py` 的 aws 路徑，`batch_detect_sentiment`、zh-TW）。記結果；`zh-TW` 不支援或被擋，就請 Brian 加 `CLOUD_DISABLE=comprehend`，記原因。

### 4.9 收尾（每做完一段就可以先 commit，不用等全部做完）

1. **README 12.9.4** 寫成表：`實機｜日期時間｜region｜模型｜結果｜耗時｜模型呼叫次數｜備註`，開頭先寫第 2 節的實際設定。
2. **ARCHITECTURE**：`bedrock_provider.py` 的「尚未用真的 Workshop 憑證測過（模型 ID 待確認）」改成實測日期、`us.anthropic.claude-opus-5-5`、us-west-2；第 5 節外部服務各列的「尚未實測」改成實測結果，沒測的寫原因；開頭「最後更新」寫這次的 commit 與「AWS 實機串接第二份」。
3. **`docs/aws-setup.md`**：照第 3 節改第 2、3 節。
4. **`docs/submission/demo-script.md`**：錄影前檢查後面加兩行：「現場 Demo 前先重拿一次 Workshop 憑證」「21:00 之後 AWS 不能用，`.env` 改 `LLM_PROVIDER=mock`、`CLOUD_MODE=mock`」。
5. `bash scripts/run_checks.sh` 全過（仍然只跑 mock）→ commit＋push。伺服器**不動**（鐵律 38）。

## 5. 明確不做、待決定（README 第 7、8 節）

**明確不做（今天）**：
- 換模型（Sonnet、Fable）或同時開多個模型；只用 Opus 5.5。
- Bedrock embedding（F-16，`BEDROCK_EMBED_MODEL_ID`）：知識庫目前 recall@5 已 100%，今天不開。
- Translate、Rekognition、Polly（F-38～F-40，P2）。
- 把 AWS 憑證放到伺服器（鐵律 38）。

**待決定（Brian）**：
- 後台引導式工作頁的提問與總結句要不要改成呼叫模型（README 第 23 節既有待決定）。這是新功能，不是串接；今天不做，除非 Brian 另外交代。
- 實機 C 的錄音檔要不要進 git（是虛構內容的錄音，但 repo 是公開的）。
- 21:00 之後筆電版要切 `mock`，還是改用 Anthropic 備用（`LLM_PROVIDER=anthropic`，要另外的金鑰）。

## 6. 驗收（手動，結果記進 PROGRESS 與 README 12.9.4）

| 項目 | 通過條件 |
|---|---|
| 實機 A | `aws_check.py`：sts、bedrock 可用；其他服務可用或已記錄被擋原因 |
| F-41 實跑 | `llm_smoke.py` 最後一行「結果：通過」，model 顯示 `us.anthropic.claude-opus-5-5` |
| 實機 E | `/api/partner/health` 是 bedrock、error 空；企業端三個劇本、流程 B、流程 A 都用 Opus 5.5 跑完（或記錄失敗原因） |
| 實機 F | 憑證錯時退回 mock、看得到原因；改回後恢復 |
| 實機 D | bucket 與 Guardrail 建好（或記錄原因）；`GR-OUTPUT` 標出「一定會回本」 |
| 實機 B、C、G | 有結果或有記錄跳過的原因 |
| 文件 | README 12.9.4、PROGRESS、ARCHITECTURE（bedrock_provider、第 5 節）、`docs/aws-setup.md`、`demo-script.md` 都更新；`run_checks.sh` 全過；憑證值沒有出現在任何檔案 |
