# AWS 設定步驟（給人看的）

> 只需要 Workshop 帳號，**不用自己申請 AWS 帳號**。帳號 12/4（五）21:00 會清空；之後想繼續用，伺服器版改用 `LLM_PROVIDER=anthropic`、`CLOUD_MODE=mock`。
>
> 鐵律 6：不建立任何對外公開的資源。我們唯一建立的資源是 **S3 私有 bucket**（封鎖公開存取、1 天自動刪除）和 **Bedrock Guardrail**，都由 `scripts/aws_setup.py` 建，不要在主控台手動開 EC2、負載平衡器、API Gateway、靜態網站或任何公開網址。
>
> 鐵律 12：程式裡所有非模型類的 AWS 呼叫只經過 `backend/app/cloud/`；`CLOUD_MODE=mock` 時整個流程不需要網路與 AWS 憑證。

## 1. 登入

打開主辦單位寄來的信裡的「開發環境連結」，用**主辦單位寄信的那個信箱**登入（會寄驗證碼到那個信箱）。信裡附的 PDF 說明書，下載密碼寫在同一封信最上面。

## 2. 開主控台

按「Open AWS Console」，看 Workshop 活動頁的 **Accessible Regions**（我們這場是 us-east-1、us-west-2）；**用 us-west-2**，也就是 Console 預設開的那個。`.env` 填 `AWS_REGION=us-west-2`。

## 3. 確認 Claude 能用

主控台搜尋「Bedrock」→ 左邊「Model catalog」→ 選 **Claude Opus 5.5** →「Open in playground」→ 打「你好」。Brian 決定品質優先，Demo 影片可以剪掉等待的部分；**不要自己換成 Sonnet**，要換由 Brian 決定。今天只用 Opus 5.5（主辦規定「只啟用專案需要的模型」）。

- 如果跳出 Anthropic 的「use case」表單：用途寫「NTU × Hua Nan fintech hackathon prototype, mock data only」，網址填 GitHub repo，送出後馬上就能用。
- 能回答後，在模型頁面找 **Inference profile ID**（通常是 `us.anthropic.` 開頭），這就是 `.env` 的 `BEDROCK_MODEL_ID`。不要自己猜 ID。
- 12/4 實際用的是 `BEDROCK_MODEL_ID=us.anthropic.claude-opus-5-5`（Console 上的基礎模型 ID `anthropic.claude-opus-5-5`，推論路由選「地理」，加上 `us.` 前綴；`scripts/llm_smoke.py` 已實測通過）。出現 `ValidationException` 或 `AccessDenied` 時，到 Cross-region inference 頁照抄 ID。

## 4. 看其他服務有沒有被擋

主控台依序打開 Transcribe、Comprehend、S3（P2 才會用到 Translate、Rekognition、Polly）。頁面出現「not authorized」或「AccessDenied」，代表主辦單位沒開放，那項就維持示範模式：`.env` 的 `CLOUD_DISABLE` 填服務代號（逗號分隔，可用 `s3`、`transcribe`、`guardrails`、`comprehend`），不影響 demo。之後跑 `aws_check.py` 也會自動檢查一次。

## 5. 拿鑰匙

回 Workshop 頁面按「Get AWS CLI credentials」，把那三行（`AWS_ACCESS_KEY_ID`、`AWS_SECRET_ACCESS_KEY`、`AWS_SESSION_TOKEN`）貼進**筆電**的 `.env`，再填 `AWS_REGION`、`BEDROCK_MODEL_ID`、`LLM_PROVIDER=bedrock`。

**不要**貼進聊天、GitHub、簡報或截圖。`.env` 不會進 git（T-HN-006 會檢查）。

## 6. 建資源（只要做一次）

在 repo 根目錄執行：

```bash
backend/.venv/bin/python scripts/aws_setup.py
```

它會：

1. 建 S3 bucket `banking-agent-hackathon-<帳號後 6 碼>-<隨機 4 碼>`：封鎖公開存取四項全開、預設加密、生命週期 1 天自動刪除、關閉 ACL。已經建過就沿用，只把設定再套一次。
2. 依 `backend/app/cloud/guardrail_policy.py` 建 Guardrail（拒絕主題：保證獲利或保本、明牌、借錢投資；個資：身分證字號、銀行帳號遮蔽；內容過濾；INPUT 的 prompt attack），並發布一個版本。已經建過就更新再發布新版本。

把它最後印出的幾行填進 `.env`（這些不是秘密）：`S3_BUCKET`、`BEDROCK_GUARDRAIL_ID`、`BEDROCK_GUARDRAIL_VERSION`，再加 `CLOUD_MODE=aws`。

Guardrail 建失敗（例如帳號沒開放 Standard 層）：`.env` 加 `CLOUD_DISABLE=guardrails`，合規第二層改用離線規則（同一份 `guardrail_policy.py`＋`data/wealth/policy.json` 的禁止用語）。

## 7. 檢查

```bash
backend/.venv/bin/python scripts/aws_check.py
```

每個服務一行「服務｜可用／被擋／未設定／憑證過期」，**不會印出任何憑證值**。全部可用後 `docker compose up -d --build`，畫面頂端狀態列（`GET /api/cloud/status`）應該是綠燈；灰燈＝示範模式，紅燈＝錯誤（滑鼠移上去看原因）。

## 8. 鑰匙過期時

畫面或 `aws_check.py` 顯示「憑證過期」，只要重做第 5 步（換掉 `.env` 的三行），再 `docker compose up -d`。bucket 和 Guardrail 不用重建。

**現場 Demo（17:30）前**，不管有沒有過期，都先重拿一次三行，覆蓋 `.env` 再重啟（臨時憑證效期只有幾小時，避免 demo 中途過期）。

過期期間程式不會默默換成假結果：有示範結果的檔案（例如 `meeting_wang.m4a`）會標「示範結果（AWS 呼叫失敗）」與錯誤原因；沒有的就把錯誤回給 Agent。

## 9. demo 當天

錄影前先跑一次 `aws_check.py`；如果 AWS 出狀況，把 `.env` 改成 `CLOUD_MODE=mock`、`LLM_PROVIDER=anthropic`（或 `mock`）再錄。用 Opus 5.5 慢不算失敗（後台流程 B 約 2 分鐘、流程 A 約 3 分鐘），影片剪掉等待即可。

**唯一的硬限制：Workshop 環境 12/4 21:00 關閉**，帳號內資源全部清除；21:00 之後筆電 `.env` 改 `LLM_PROVIDER=mock`、`CLOUD_MODE=mock`（或改用 Anthropic 備用，待決定）。

## 附：程式怎麼用這些設定

| 環境變數 | 用途 | 沒填時 |
|---|---|---|
| `CLOUD_MODE` | `mock`／`aws` | `mock`（完全離線） |
| `CLOUD_DISABLE` | 強制用示範模式的服務 | 都不強制 |
| `S3_BUCKET` | Transcribe 暫存 bucket | aws 模式下 Transcribe 回「未設定」 |
| `BEDROCK_GUARDRAIL_ID`、`BEDROCK_GUARDRAIL_VERSION` | Guardrail | aws 模式下 Guardrails 回「未設定」，改用離線規則並標出 |
| `TRANSCRIBE_LANGUAGE` | 轉寫語言 | `zh-TW` |

同一個錄音檔（以 sha256 判斷）轉過一次後，結果快取在 `data/cache/transcribe/`（不進 git），第二次不再呼叫 Transcribe。
