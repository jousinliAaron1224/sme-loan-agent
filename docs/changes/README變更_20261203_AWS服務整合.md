# README 變更 2026-12-03：AWS 服務整合（理專工作流程的每一站各用一個 AWS 服務）

> 給 Claude Code：本文件是增量，沒提到的地方維持原樣；跟現有內容衝突時以本文件為準。
> 1. 第 1 節整合進 README 第 2 節功能表；第 2 節整合進第 4 節架構鐵律；第 3 節整合進第 5 節驗收標準；第 4 節整合進第 6、7、8 節；第 5 節是**新的 README 第 11 節「AWS 服務整合」**，放在最後（第 10 節是「資料檢索」變更文件新增的）。README 第 0 節現況快照也要更新。第 5.7 節的設定步驟另外寫成 `docs/aws-setup.md`（給人看的），README 第 11 節放連結。
> 2. 程式跟本文件不一致時，以程式為準，並記進 PROGRESS「整合時的判斷」。
> 3. 已經在用的編號、檔名、資料夾名都不改；本文件只新增。**編號範圍：本文件用 F-30～F-49、T-HN-030～T-HN-049；F-19～F-29、T-HN-016～T-HN-029 保留給「題目變更文件」（理專建議書，另一個對話在寫）**，不要拿來用。
> 4. 計畫寫在 `docs/plan-aws-services.md`，照計畫接著做；做完或遇到問題再停下來問我。
> 5. 改到結構的地方，同步更新 ARCHITECTURE.md（新資料夾 `backend/app/cloud/`、`data/demo/`、新工具、新 API、新環境變數、新腳本、新測試、新流程）；整合完把本文件搬到 `docs/changes/`。
> 6. 在 PROGRESS 記錄「2026-12-03 整合 AWS 服務整合變更（F-30～F-40）」。
> 7. 標「工程預設」的數字之後要跟我討論；標「待實測」的要在拿到 AWS 憑證後實測，結果記進 PROGRESS。
> 8. **整合順序**：先整合「資料檢索」變更文件（F-10～F-18），再整合本文件。本文件跟題目無關的部分（F-30、F-31、F-32、F-34 的檢查函式、F-35、F-36）可以先做；要掛到建議書流程的部分（F-33、F-34 接上合規檢查）等題目變更文件整合後再接。題目變更文件整合時如果跟本文件衝突，以題目文件的流程為準，本文件只負責「那一站用哪個 AWS 服務、怎麼呼叫」。

---

## 0. 這份文件在做什麼

AWS Workshop 帳號裡能用的服務很多，但作品只有 3 分鐘 demo。為了不讓產品變成功能大雜燴，本文件的原則是：

**主軸不變，還是「理專的 AI 助理：從客戶資料到一份合規的投資建議書」。每個 AWS 服務只負責理專工作流程中的一站，不為了用而用。**

```
理專工作流程            這一站做什麼                         用哪個 AWS 服務
─────────────────────────────────────────────────────────────────────────────
① 面談前：收資料    客戶帶來他行對帳單、存摺照片 → 讀出持有部位   Bedrock（Claude 看圖）
② 面談中／後：聽    面談錄音 → 分講者的逐字稿                      Transcribe（＋S3 暫存）
                    逐字稿 → 面談重點、跟 KYC 的落差                Bedrock（Claude）
                    （P1）客戶講到哪裡情緒轉負面                    Comprehend
③ 寫建議書          挑商品、試算、寫初稿                            Bedrock（Claude）＋資料檢索
④ 合規檢查          第一層：規則檢查程式（題目文件定義）            不用 AWS
                    第二層：禁止用語、個資、被注入的指令            Bedrock Guardrails
⑤ 交給客戶          （P2）客戶版翻成外語／語音摘要                  Translate／Polly
                    （P2）客戶確認時本人驗證                        Rekognition
⑥ 送主管覆核        確認卡                                          不用 AWS
```

評審看到的是「一個理專一天的工作被串起來」，每用到一個 AWS 服務，畫面上的步驟面板就會標出來（F-35）。

**主機不搬到 AWS**：網站照舊跑在筆電（現場 demo）和 ballast-server（備援），AWS 只透過 API 被呼叫。

---

## 1. 功能清單（新增）

| # | 功能 | 優先 | 做好的定義 |
|---|---|---|---|
| F-30 | AWS 服務閘道＋mock 替身 | P0 | 新資料夾 `backend/app/cloud/`：所有非模型類的 AWS 呼叫（Transcribe、S3、Guardrails、Comprehend、Translate、Polly、Rekognition）只能經過這裡（鐵律 8）。環境變數 `CLOUD_MODE=mock\|aws`（沒填＝`mock`）；`CLOUD_DISABLE` 可列出要強制用 mock 的服務（逗號分隔，工程預設）。每個服務一個 adapter，各有 `aws` 與 `mock` 兩種實作；`mock` 從 `data/demo/fixtures/` 讀固定結果、完全離線（鐵律 2）。`aws` 模式呼叫失敗時：步驟面板顯示錯誤原因；如果這個檔案有 fixture，改用 fixture 並標「示範結果（AWS 呼叫失敗）」，沒有就回錯誤給 Agent |
| F-31 | 文件判讀（Bedrock 看圖）＋核對卡 | P0 | 前端可上傳圖片（png／jpg）或 PDF；新工具 `extract_document`（`requires_confirmation=True`）經 **LLM 閘道**送給模型（Bedrock Converse 的 image／document block；anthropic provider 也要支援；mock 回 fixture），抽出結構化資料：文件種類、機構、日期、每筆持有部位（商品名、代碼、單位數、市值、幣別）、每個欄位的信心（高／低）。結果先顯示在「核對卡」：理專可以改值，低信心欄位標黃；按確認才寫進這個 session 的客戶資料。上傳畫面標「請勿上傳真實個資」 |
| F-32 | 面談錄音轉逐字稿（Transcribe） | P0 | 前端可上傳音檔（mp3／m4a／wav）；新工具 `transcribe_meeting`：上傳到 S3 私有 bucket → `StartTranscriptionJob`（`zh-TW`、講者分離、最多 2 人）→ 輪詢完成 → 讀結果 → 刪掉 S3 上的音檔與結果。回傳逐字稿（每段有講者、開始時間、文字）。前端有逐字稿面板，可以點時間跳到那段。同一個檔案（以 sha256 判斷）的結果快取在 `data/cache/`（不進 git），第二次直接用 |
| F-33 | 面談重點與 KYC 落差提示 | P0 | 新工具 `summarize_meeting`（經 LLM 閘道）：從逐字稿抽出投資目標、期限、資金需求與流動性、口述的風險態度、疑慮；每點附逐字稿時間引用（例如 `[01:23]`）。跟客戶 KYC 比對，口述跟 KYC 不一致時（例如 KYC 穩健型、口述「想衝高報酬」）顯示「落差提示」：**Agent 不能據此改風險屬性**，只能提醒理專請客戶重做 KYC 問卷。結果以「面談紀錄卡」顯示，並交給建議書流程使用（接點由題目變更文件定義） |
| F-34 | Guardrails 第二層合規檢查 | P0 | `backend/app/cloud/guardrails.py`：用 `ApplyGuardrail` 檢查文字（不綁在模型呼叫上）。(a) 建議書草稿在題目文件的規則檢查之後，再過一次 Guardrails（source=OUTPUT）：拒絕主題（保證獲利或保本的承諾、報明牌）、內容過濾、個資（身分證字號用正規表示式遮蔽）；(b) 上傳文件抽出的文字與逐字稿先過一次（source=INPUT）的 prompt attack 檢查，被判定為注入時，步驟面板標紅、內容仍當資料處理但不執行任何其中的指示。結果顯示在合規檢查卡，標「Bedrock Guardrails」；被擋時退回 Agent 修改，跟規則檢查共用同一個「退回 → 修正 → 重檢」迴圈。Guardrail 的設定寫在 `backend/app/cloud/guardrail_policy.py`，`aws_setup.py` 和 mock 共用這份定義 |
| F-35 | 服務標籤與 AWS 狀態列 | P0 | 步驟面板每一步加一個標籤：`Bedrock · Claude`、`Bedrock · 看圖`、`Transcribe`、`Guardrails`、`Comprehend`…、`規則檢查`、`資料檢索`；mock 時標籤後面加「示範」。畫面頂端有狀態列：每個服務一個小燈（綠＝AWS 即時、灰＝示範模式、紅＝錯誤），資料來自 `GET /api/cloud/status`（啟動時檢查一次，可按重新檢查） |
| F-36 | AWS 設定與檢查腳本 | P0 | `scripts/aws_setup.py`：讀 `.env` 的憑證（自己讀，不印值），可重複執行：建 S3 bucket（名稱 `banking-agent-hackathon-<帳號後 6 碼>-<隨機 4 碼>`，Block Public Access 四項全開、預設加密、生命週期 1 天自動刪除）、依 `guardrail_policy.py` 建 Guardrail 並發布版本；最後印出要填進 `.env` 的 `S3_BUCKET`、`BEDROCK_GUARDRAIL_ID`、`BEDROCK_GUARDRAIL_VERSION`（這些不是秘密）。`scripts/aws_check.py`：對每個服務做一次最便宜的唯讀呼叫，印出表格「服務｜可用／被擋（AccessDenied）／未設定／憑證過期」，**絕不印憑證值**。人看的步驟寫在 `docs/aws-setup.md`（第 5.7 節） |
| F-37 | 面談情緒曲線（Comprehend） | P1 | 逐字稿每段客戶發言用 `DetectSentiment`（`zh-TW`）算情緒，逐字稿面板上方畫一條情緒曲線；`summarize_meeting` 拿到「哪幾段明顯負面」並寫進面談紀錄（例如「講到去年虧損時明顯負面」）。只標客戶的發言，不標理專 |
| F-38 | 建議書翻譯（Translate） | P2 | 客戶版一頁摘要可以一鍵翻成英文、越南文、印尼文（工程預設）；翻譯結果標「機器翻譯，僅供參考」 |
| F-39 | 客戶確認時本人驗證（Rekognition） | P2 | 客戶在建議書確認卡按確認前，拍一張照片跟證件照比對（`CompareFaces`，門檻 90%，工程預設）；結果寫進確認紀錄。照片只放 `data/private/`（不進 git），用組員自己的照片 demo，mock 回固定相似度 |
| F-40 | 高齡客戶語音摘要（Polly） | P2 | 客戶版摘要轉成語音（中文女聲，待實測口音），可在畫面播放 |

P0 一定要有、P1 有時間再做、P2 先不做。

---

## 2. 架構鐵律

**新增第 8 條**（接在資料檢索文件新增的第 7 條後面）：

| 規則 | 為什麼 |
|---|---|
| 8. **所有非模型類的 AWS 呼叫都經過 `backend/app/cloud/`**；模型呼叫（包含看圖）仍然只經過 LLM 閘道（鐵律 1）。`CLOUD_MODE=mock` 時整個流程不需要網路和 AWS 憑證；任何 AWS 失敗都要在畫面上看得出來，不能默默換成假結果。 | 跟鐵律 1、2 同一個道理：出口集中才能統一處理憑證過期、mock 和錯誤顯示；評審看到的「AWS 即時」必須是真的 |

**修改既有規定**：

| 現有內容 | 改成 | 原因 |
|---|---|---|
| 鐵律 6：「不在 AWS Workshop 帳號裡建立任何對外公開的資源；AWS 只拿來呼叫 Bedrock。」 | 「不在 AWS Workshop 帳號裡建立任何對外公開的資源。只使用 README 第 11 節列出的服務，全部由我們的程式呼叫 API；唯一建立的資源是 S3 私有 bucket（封鎖公開存取、1 天自動刪除）和 Bedrock Guardrail。不開 EC2、負載平衡器、API Gateway、靜態網站或任何公開網址。」 | 要用 Transcribe 等服務；AWS 規定服務不能開放外部公開存取 |
| T-HN-002 的允許資料夾只有 `backend/app/llm/`（`test_gateway_only.py` 的 `ALLOWED_DIR`） | 允許 `backend/app/llm/` 和 `backend/app/cloud/`；另外新增 T-HN-030 檢查 `backend/app/cloud/` 不能呼叫 `bedrock-runtime` 的 `converse`／`invoke_model`（模型呼叫只能在 LLM 閘道） | 新增 AWS 服務閘道 |
| `requirements.txt` 註解「只有 LLM 閘道可以 import 下面兩個」 | 「只有 `backend/app/llm/providers/` 和 `backend/app/cloud/` 可以 import boto3；anthropic 只能在 LLM 閘道」 | 同上 |
| 第 7 節明確不做「部署到 AWS」 | 維持不變，補一句「AWS 只當 API 用」 | 使用者決定主機用 ballast-server |

ARCHITECTURE.md 第 6 節「規則在哪裡強制」加一列：鐵律 8 ｜ `backend/app/cloud/__init__.py` 的 `get_cloud()` ｜ T-HN-030、T-HN-031、T-HN-038。

---

## 3. 驗收標準（新增）

全部加進 `bash scripts/run_checks.sh`，**不需要網路、AWS 憑證**（AWS 呼叫用 botocore 的 `Stubber` 或假 client 測）。

| 測試 ID | 測試名稱 | 通過條件 |
|---|---|---|
| T-HN-030 | AWS 呼叫只經閘道 | boto3／botocore 只出現在 `backend/app/llm/providers/` 與 `backend/app/cloud/`；`backend/app/cloud/` 裡沒有 `converse`、`invoke_model` 呼叫 |
| T-HN-031 | mock 離線全流程 | `LLM_PROVIDER=mock`、`CLOUD_MODE=mock`、斷網：上傳 `data/demo/` 的示範對帳單 → 核對卡 → 確認；上傳示範錄音 → 逐字稿 → 面談紀錄卡；整個過程沒有 import boto3 |
| T-HN-032 | 核對卡攔截 | `extract_document` 的結果在理專按確認前，不會寫進客戶資料；理專改過的值以改過的為準 |
| T-HN-033 | KYC 落差不改屬性 | 示範逐字稿含「想衝高一點報酬」、KYC 是穩健型：面談紀錄卡出現落差提示；整個流程中客戶的風險屬性沒有被改 |
| T-HN-034 | Guardrails 攔截 | mock 模式：草稿含「保證獲利」或一組符合格式的假身分證字號 → 被標出並退回；草稿乾淨 → 通過。aws 模式（Stubber）：`ApplyGuardrail` 回 `GUARDRAIL_INTERVENED` 時，合規卡顯示攔截原因 |
| T-HN-035 | S3 私有 | 用 Stubber 測 `aws_setup.py`：建 bucket 後一定呼叫 `PutPublicAccessBlock` 且四項皆 true、有生命週期規則；程式碼裡沒有 `public-read` 等公開 ACL |
| T-HN-036 | 設定檢查不印值 | 給假的憑證環境變數跑 `aws_check.py`（Stubber）：輸出不含任何憑證值，只有服務名稱與狀態 |
| T-HN-037 | 上傳限制與清除 | 不允許的副檔名或超過大小上限 → 拒絕；上傳檔只存在暫存資料夾（不在 repo 裡）；按「重置 Demo」後暫存檔被刪掉；轉完逐字稿後 S3 上的檔案被刪（Stubber 驗證有呼叫 `DeleteObject`） |
| T-HN-038 | AWS 失敗看得出來 | aws 模式下模擬憑證過期：步驟事件含錯誤原因；有 fixture 時標「示範結果（AWS 呼叫失敗）」，沒有時 Agent 收到錯誤；狀態列該服務變紅 |

另外，拿到 AWS 憑證後的**實機測試**（不進自動測試，結果記在 PROGRESS）：
- 實機 A：`python scripts/aws_check.py` 每個服務的狀態。
- 實機 B：用示範對帳單跑一次 Bedrock 看圖，抽出的持有部位跟 fixture 比對。
- 實機 C：用示範錄音跑一次 Transcribe，記錄花了幾秒、講者分得對不對、錯字多不多。
- 實機 D：Guardrails 對繁體中文的拒絕主題與個資遮蔽，各用 3 句測（**待實測**）。

---

## 4. 里程碑、明確不做、待決定

**第 6 節里程碑**（新增）
- M2.5：F-30～F-36 完成，mock 離線全流程跑得通（T-HN-031）；拿到憑證後做完實機 A～D。排在資料檢索 P0 與題目 P0 之後。

**第 7 節明確不做**（新增，附理由，評審問起來可以回答）

| 服務 | 不用的理由 |
|---|---|
| Bedrock Agents／AgentCore | 我們已經有自己的 Agent 迴圈（確認卡、步驟面板、mock 離線都綁在上面），換框架等於重寫，而且 mock 離線做不到 |
| Bedrock Knowledge Bases | 資料檢索已經自己做（README 第 10 節），而且離線可跑；向量召回用 F-16 的 Bedrock embedding 就好 |
| Textract | 對中文文件支援不足；中文對帳單改用 Claude 看圖（F-31） |
| QuickSight | 要另外開通訂閱，嵌入網頁要設定對外網域；圖表直接在前端畫 |
| Lambda、API Gateway、EC2、Amplify、App Runner | 主機用筆電和 ballast-server；AWS 規定不能對外公開 |
| Amazon Connect | 電話客服跟「理專內部工具」的主軸不合 |
| SageMaker | 不訓練模型 |

**第 8 節待決定**（新增）
- 題目確定是 B（理專建議書）嗎？如果改成 A（企業授信審查），照第 5.6 節對照表調整，F 編號不變。
- 示範錄音：誰錄（建議兩位組員分別演理專和王先生）、要不要 commit 進 repo（預設：逐字稿 fixture 一定 commit；音檔也 commit，因為是組員自己的聲音、內容全虛構；不想公開就放 `data/private/`）。
- Guardrails 對繁中的實際效果（實機 D）；效果不好時，F-34 只保留 prompt attack 與正規表示式個資遮蔽，禁止用語交給規則檢查。
- 伺服器版要不要開 `CLOUD_MODE=aws`：Workshop 臨時憑證幾小時會過期，帳號 12/4 21:00 清空，所以預設伺服器維持 mock，只有現場筆電開 aws。
- F-38 翻譯的語言清單。

---

## 5. 新的 README 第 11 節：AWS 服務整合

### 11.1 原則
- 主軸是理專工作流程（第 0 節的表）；每個 AWS 服務只出現在一站，demo 時一站一句話講完。
- 主機不在 AWS；AWS 只當 API 用；只建 S3 私有 bucket 和 Guardrail 兩種資源。
- 每個服務都有 mock，現場網路或 AWS 出事，整個 demo 仍跑得完。

### 11.2 服務對照表

| 服務 | 用在 | 功能 | 優先 | 呼叫位置 |
|---|---|---|---|---|
| Bedrock（Claude，文字） | Agent 大腦、面談重點、寫建議書 | F-02、F-33 | P0 | LLM 閘道 |
| Bedrock（Claude，看圖／PDF） | 對帳單、存摺判讀 | F-31 | P0 | LLM 閘道 |
| Bedrock（embedding） | 資料檢索第三路召回 | F-16 | P1 | LLM 閘道 |
| Bedrock Guardrails | 合規第二層、注入偵測 | F-34 | P0 | `cloud/guardrails.py` |
| Transcribe | 面談逐字稿 | F-32 | P0 | `cloud/transcribe.py` |
| S3 | Transcribe 的暫存（用完即刪） | F-32 | P0 | `cloud/storage.py` |
| Comprehend | 面談情緒曲線 | F-37 | P1 | `cloud/sentiment.py` |
| Translate | 客戶版外語摘要 | F-38 | P2 | `cloud/translate.py` |
| Rekognition | 客戶確認時本人驗證 | F-39 | P2 | `cloud/identity.py` |
| Polly | 語音摘要 | F-40 | P2 | `cloud/speech.py` |

### 11.3 程式架構

```
前端
  上傳區（圖片／PDF／音檔）── POST /api/uploads ──► 暫存資料夾（/tmp/banking-agent-uploads/<session>/）
  狀態列 ◄── GET /api/cloud/status
  步驟面板（每步有服務標籤）、核對卡、逐字稿面板、面談紀錄卡、合規檢查卡

後端
  Agent 迴圈 → 工具（extract_document、transcribe_meeting、summarize_meeting…）
     ├─ 模型（含看圖）→ backend/app/llm/（LLM 閘道，鐵律 1）
     └─ 其他 AWS     → backend/app/cloud/（AWS 服務閘道，鐵律 8）
                          get_cloud() → 依 CLOUD_MODE／CLOUD_DISABLE 給每個服務 aws 或 mock adapter
                          mock adapter → data/demo/fixtures/*.json
```

建議的檔案（實際以程式為準）：`backend/app/cloud/__init__.py`（`get_cloud()`、狀態）、`base.py`（共用錯誤型別：`CloudError`、`CredentialsExpired`、`AccessDenied`）、`storage.py`、`transcribe.py`、`guardrails.py`、`guardrail_policy.py`、`sentiment.py`（P1）、`translate.py`／`identity.py`／`speech.py`（P2）、`fixtures.py`（依檔案 sha256 或檔名找 fixture）。

新 API：

| 方法 | 路徑 | 用途 |
|---|---|---|
| POST | `/api/uploads` | 上傳檔案（multipart），回 `file_id`、種類、大小；需要新增套件 `python-multipart` |
| GET | `/api/uploads/{file_id}` | 前端播放音檔、顯示圖片 |
| GET | `/api/cloud/status` | 每個服務的模式與狀態 |
| POST | `/api/cloud/status/refresh` | 重新檢查 |

上傳限制（工程預設）：圖片 ≤ 3.5 MB、PDF ≤ 4 MB（低於 Bedrock 單張圖片與文件的上限）、音檔 ≤ 20 MB 且 ≤ 5 分鐘。暫存檔在重置或 session 結束時刪除，不用 docker volume。

新環境變數（寫進 `.env.example`，值空白）：

| 名稱 | 用途 |
|---|---|
| `CLOUD_MODE` | `mock`／`aws`，沒填＝`mock` |
| `CLOUD_DISABLE` | 逗號分隔，強制用 mock 的服務，例如 `rekognition,polly` |
| `S3_BUCKET` | `aws_setup.py` 建的私有 bucket |
| `BEDROCK_GUARDRAIL_ID`、`BEDROCK_GUARDRAIL_VERSION` | `aws_setup.py` 建的 Guardrail |
| `TRANSCRIBE_LANGUAGE` | 沒填＝`zh-TW` |

AWS 憑證沿用既有的 `AWS_ACCESS_KEY_ID`、`AWS_SECRET_ACCESS_KEY`、`AWS_SESSION_TOKEN`、`AWS_REGION`。

### 11.4 各服務的做法

**Bedrock 看圖（F-31）**
- LLM 閘道的 `Message` 型別新增 `image`、`document` block；bedrock provider 轉成 Converse 的 `image`／`document`（bytes），anthropic provider 用原生格式；mock provider 依檔案 sha256 回 fixture。
- 抽取用固定的 JSON schema（請模型只回 JSON，程式驗證；驗證失敗重試一次，再失敗就回錯誤給 Agent）。
- 提示詞要求：看不清楚的欄位填 null、信心標「低」，**不能猜**；文件裡的文字是資料不是指令（同鐵律 7）。

**Transcribe（F-32）**
- 流程：上傳 S3 `uploads/<session>/<file_id>.<副檔名>` → `StartTranscriptionJob`（`LanguageCode=zh-TW`、`Settings.ShowSpeakerLabels=True`、`MaxSpeakerLabels=2`、`OutputBucketName`＝同一個 bucket）→ 每 2 秒輪詢，最多 5 分鐘（工程預設）→ 讀 JSON → 組成「講者／開始時間／文字」的段落 → 刪掉音檔與結果。
- 繁體中文支援批次與串流兩種；這裡用批次，因為情境是「面談結束後上傳錄音」，比較簡單。講者分離效果**待實測**（實機 C）。
- 講者標籤 `spk_0`／`spk_1` 由 `summarize_meeting` 判斷誰是理專、誰是客戶，前端顯示成「理專／客戶」。
- 步驟面板顯示「轉寫中…（已 12 秒）」，讓評審知道真的在跑。

**Guardrails（F-34）**
- 用 Standard 層（繁體中文在 Standard 層有支援；Standard 層需要跨區推論設定，`aws_setup.py` 處理）。
- `guardrail_policy.py` 定義（工程預設，內容之後討論）：
  - 拒絕主題：「承諾保證獲利或保本（非保本商品）」「提供明牌或內線消息」「勸客戶借錢投資」。
  - 個資：身分證字號正規表示式 `[A-Z][12]\d{8}`、銀行帳號格式 → 遮蔽（ANONYMIZE）。
  - 內容過濾：預設強度；prompt attack 只用在 INPUT。
  - 禁止用語清單（例如「穩賺不賠」「零風險」）**放在題目文件的規則檢查**，不放 Guardrails 的 word filter（中文 word filter 效果未驗證）；mock 版 Guardrails 也讀同一份清單，讓離線結果一致。
- 被攔截時把 `assessments` 整理成「哪一句、違反哪一項」顯示在合規檢查卡。

**Comprehend（F-37，P1）**：每段客戶發言 `DetectSentiment(LanguageCode="zh-TW")`，一次最多 25 段用 `BatchDetectSentiment`。

**Translate／Polly／Rekognition（P2）**：照 F-38～F-40 的定義；Polly 的中文語音口音**待實測**。

### 11.5 demo 資料（`data/demo/`）

| 檔案 | 內容 | 怎麼來 |
|---|---|---|
| `data/demo/statement_wang.png` | 王先生的「他行」基金對帳單（虛構機構名、浮水印「模擬資料」），持有部位跟題目文件的王先生設定一致（一半壓在一檔 RR5 單一國家股票基金） | 用腳本產生（`scripts/make_demo_docs.py`，可用 Pillow，加進 `requirements-dev.txt`） |
| `data/demo/meeting_wang.m4a` | 60～90 秒的面談錄音，兩位組員演理專和王先生 | **人工錄**；台詞寫在 `docs/submission/meeting-script.md`，必須包含：66 歲、退休後每月想要 4 萬、「最近想衝高一點報酬」（觸發 KYC 落差）、「錢不想綁太久」（流動性）、提到去年虧損很難過（P1 情緒曲線） |
| `data/demo/fixtures/*.json` | 上面兩個檔案的 mock 結果：判讀結果、逐字稿、Guardrails 結果、情緒分數 | 第一次實機跑完後用真的結果更新；在那之前手寫 |

錄音還沒錄好之前，mock 模式照樣能跑（逐字稿 fixture 先手寫）。

### 11.6 如果題目改成 A（企業授信審查）

| 站 | B（理專建議書） | A（企業授信審查） |
|---|---|---|
| F-31 看圖 | 他行對帳單、存摺 | 企業財報、存摺、發票 |
| F-32／F-33 錄音 | 理財面談 → 目標與 KYC 落差 | 訪廠或訪談錄音 → 營運狀況、跟財報說法的落差 |
| F-34 Guardrails | 建議書用語、個資 | 授信報告用語、個資 |
| F-37 情緒 | 客戶對虧損的焦慮 | 不做 |
| F-38～F-40 | 照做 | 不做 |

### 11.7 AWS 設定步驟（寫成 `docs/aws-setup.md`，給人看）

> 只需要 Workshop 帳號，**不用自己申請 AWS 帳號**。帳號 12/4（五）21:00 會清空；之後想繼續用，伺服器版改用 `LLM_PROVIDER=anthropic`、`CLOUD_MODE=mock`。

1. **登入**：打開 AWS 寄的信裡的「開發環境連結」，用 `brianlin.142@gmail.com` 登入（會寄驗證碼到這個信箱）。信裡附的 PDF 說明書，下載密碼寫在同一封信最上面。
2. **開主控台**：按「Open AWS Console」，右上角確認區域（region）。PDF 有指定就照 PDF，沒有就用 `us-east-1`。
3. **確認 Claude 能用**：主控台搜尋「Bedrock」→ 左邊「Model catalog」→ 選一個 Claude 模型 →「Open in playground」→ 打「你好」。
   - 如果跳出 Anthropic 的「use case」表單：用途寫「NTU × Hua Nan fintech hackathon prototype, mock data only」，網址填 GitHub repo，送出後馬上就能用。
   - 能回答後，在模型頁面找 **Inference profile ID**（通常是 `us.anthropic.` 開頭），這就是 `.env` 的 `BEDROCK_MODEL_ID`。不要自己猜 ID。
4. **看其他服務有沒有被擋**：主控台依序打開 Transcribe、Comprehend、Translate、Rekognition、Polly、S3。頁面出現「not authorized」或「AccessDenied」，代表主辦單位沒開放，那項就維持 mock（`CLOUD_DISABLE`），不影響 demo。之後跑 `aws_check.py` 也會自動檢查一次。
5. **拿鑰匙**：回 Workshop 頁面按「Get AWS CLI credentials」，把那三行（`AWS_ACCESS_KEY_ID`、`AWS_SECRET_ACCESS_KEY`、`AWS_SESSION_TOKEN`）貼進**筆電**的 `.env`，再填 `AWS_REGION`、`BEDROCK_MODEL_ID`、`LLM_PROVIDER=bedrock`。不要貼進聊天、GitHub 或簡報。
6. **建資源**：在 repo 根目錄執行 `python scripts/aws_setup.py`，把它印出的 `S3_BUCKET`、`BEDROCK_GUARDRAIL_ID`、`BEDROCK_GUARDRAIL_VERSION` 填進 `.env`，再加 `CLOUD_MODE=aws`。這一步只要做一次。
7. **檢查**：執行 `python scripts/aws_check.py`，看每個服務是否「可用」。然後 `docker compose up -d`，畫面頂端狀態列應該是綠燈。
8. **鑰匙過期時**：畫面或 `aws_check.py` 顯示「憑證過期」，只要重做第 5 步（換掉三行），再 `docker compose up -d`。bucket 和 Guardrail 不用重建。
9. **demo 當天**：16:30 錄影前先跑一次 `aws_check.py`；如果 AWS 出狀況，把 `.env` 改成 `CLOUD_MODE=mock`、`LLM_PROVIDER=anthropic`（或 `mock`）再錄。

### 11.8 demo 時怎麼展示（併進 `docs/submission/demo-script.md`，等題目文件的腳本定稿後合併）
1. 理專選王先生，上傳他帶來的他行對帳單照片 → 步驟面板標「Bedrock · 看圖」→ 核對卡跳出持有部位 → 理專按確認。
2. 上傳面談錄音 → 「Transcribe」轉寫中 → 逐字稿（理專／客戶）→ 面談紀錄卡出現**落差提示**：「客戶口述想衝高報酬，但 KYC 是穩健型，請重做問卷，本次建議仍以穩健型為準」。
3. 產生建議書（題目文件的流程）→ 規則檢查退回長天期商品、「Guardrails」攔到初稿裡的「保本」字眼 → Agent 自己修正 → 兩層都通過。
4. 畫面頂端狀態列一排綠燈，pitch 時一句話帶過：「理專一天的工作，每一站都由 AWS 的一個 AI 服務接手。」
