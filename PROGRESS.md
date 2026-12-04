# PROGRESS：發生了什麼

## 2026-12-04 合併組員 feat/personal-loan-web（f084cf8）

- 合併組員 feat/personal-loan-web（f084cf8）進 `sme-loan-agent`，官網個人端（`#/personal`、`#/personal/loan`、`#/personal/checkup`、`#/personal/accounts`）上線。
- 衝突只有 `web/src/other/GuideChat.tsx`：開場保留 F-325（兩句同一泡泡、先身分選項再主題選項），主題選項換成組員的新清單（試算個人信貸、看帳戶與支出取代規劃退休、帳戶轉帳問題）；功能卡照組員改成只畫目錄裡有的 id、目錄欄位優先（註解用鐵律 33）。
- 測試編號：組員 `test_personal_finance.py` 用 T-HN-203～207，跟 UI／UX 第四份撞號（第四份已在用），改成 T-HN-221～225；`test_personal_loan.py` 檔頭註解 T-HN-155～159 改成實際用的 T-HN-216～220。之後零星 UI 修正從 T-HN-226 起。
- 驗證：`web`、`frontend` build 通過；`bash scripts/run_checks.sh` 832 項通過、recall@5 100%。`Dockerfile` 已整個 COPY `data/partner`，個人端資料會進映像檔。
## 2026-12-04 個人信貸對話直接帶入

- 客戶在信貸對話提供的資料經驗證後直接填入可編輯欄位，助理接著追問或重算。從帳本帶入收支與送件各自使用既有確認卡。

## 2026-12-04 個人信貸問答與還款情境

- 個人信貸助理可依目前填寫內容回答生活緩衝、月付與方案等問題。問答沿用 LLM 閘道與試算引擎，資料變更仍經客戶確認。
- 收入減少改為選填。方案、對話與草稿依目前收入試算，客戶填入正值後才顯示額外情境，可從表單清除。

## 2026-12-04 個人收支對話工作區

- 帳本和健檢沿用信貸的雙欄介面，左欄對話，右欄頂部提供常用選項，下方可捲動查看明細或試算。手機可從頁底展開對話。帳本依目前套用的帳戶與日期查詢訂閱、每日支出及待分類交易，回覆可定位到明細並帶入健檢。
- 健檢對話可續調存款目標與每月支出。LLM 擷取參數，後端驗證後用既有邏輯試算。分類及方案各自經客戶確認後儲存。
- 兩頁的助理可直接回答帳本及健檢問題。查全部花費以套用的帳戶與日期為準，合計沿用帳本入帳規則。名詞解釋可引用帳本及目前試算的數字，並可從對話詢問下一步。
- Mock Demo 驗證每月少花 2,000 元後，預估結餘 3,000 → 5,000 元，達標時間 10 → 6 個月。前端 build 與帳本、健檢、信貸的 10 項既有測試通過。

## 2026-12-04 個人端頁面精簡

- 帳本與健檢移除重複的返回連結及資料日期。交易日期、查詢期間、收支匯入確認及存款達標日期保留在操作中。
- 試算表單採用客戶輸入的資料，移除預設案例快捷鍵。收入證明可載入範例，送出前仍會顯示模擬申請確認。

## 2026-12-04 個人端其他業務卡片

- 個人金融首頁的「其他業務」移入服務卡片區，沿用企業端的圖示、說明及「開始辦理」按鈕，連到 AI 小幫手。

## 2026-12-04 個人端共用帳本與健檢

- 個人端以遠端 `sme-loan-agent` 的 `1970119` 為基準。官網保留新版首頁、企業服務頁及「其他」AI 小幫手。個人首頁使用同套服務卡片，下方保留「其他業務」連結。信貸使用新版對話與工作頁併排版型，三項個人服務接上小幫手功能目錄，停用退休試算入口。
- 企業服務分派沿用遠端。個人信貸的步驟與取件 API 各自保存。原個人信貸測試編號與遠端引導式工作頁重疊，整合後採 T-HN-216～220。
- 陳小安（虛構）的帳本共用帳務查詢與統計邏輯，保留帳戶間轉帳和信用卡繳款明細。總額排除內部轉帳及已對應刷卡消費的繳款。分類經客戶確認後，帳本與健檢使用同一份分類資料。
- 健檢帶入帳本的帳戶範圍和日期，月底推估列出已發生支出、尚未扣的固定支出及剩餘天數的日常推估。存款目標 30,000 元在每月剩 3,000 元時需 10 個月。影音、雲端與外送合計少花 2,000 元後，每月剩 5,000 元，預估 6 個月達標。
- 信貸確認卡顯示最近完整月的來源，帶入實領 50,000 元、生活支出 42,000 元及既有月付 5,000 元。14 萬元方案月付 2,706.59 元，加入新貸款後現況預估 65 個月達標，節省情境預估 14 個月。草稿採客戶確認的實際收支。
- 操作步驟與數字見 [個人端 Demo](docs/demo-personal-loan.md)。`web` 的 `npm run build` 通過。使用正式 build 搭配本機 mock API 的 DOM 測試，從首頁走完分類確認、存款健檢、信貸帶入、方案比較與模擬送件，也驗證企業服務及 AI 小幫手的個人信貸導流。
- 在 Windows 暫存相容設定下執行 `bash scripts/run_checks.sh`，827 項測試通過，知識庫 recall@5 為 100%。

## 2026-12-04 官網個人信貸

- 以預設分支的官網分站版本 `45197f9` 為基準。首頁沿用個人／企業分流，個人信貸在 `#/personal/loan`，企業工作台在 `#/business`。個人端與企業端各自保存對話和申請進度。
- 個人問答沿用企業端的中央開場、用途選項、對話旁工作頁、欄位高亮、下一步摘要、文件預覽與確認卡。離線 mock 可帶入資料並完成送件。
- 18 萬翻修案可延後 4 萬工程。收入少 5,000 元後，18 萬案的結餘為 6,520.10 元，14 萬案的結餘為 7,293.41 元。生活緩衝是 7,000 元，兩案的月付各自維持原值。
- 送出後官網顯示案件編號與「待銀行審查」。個人取件沿用銀行端 token 契約，詳細欄位見 [後台交接](docs/後台交接/個人信貸案件.md)。行員介面由後台端接手。
- 示範者可依 [個人信貸 Demo](docs/demo-personal-loan.md) 操作。個人資料使用單一 Demo 對話及 JSON 案件快照。
- 驗證結果：120 項個人信貸、企業貸款、企業開戶及分站測試通過。官網 build、React 入口渲染、架構檢查均通過。本機 HTTP 走完固定案例，銀行端憑 token 取回同案號，企業的對話沒有被個人操作切換。瀏覽器主機無法連線，這次沒有執行實際畫面點選。

## 現在在做什麼／下一步

**產品方向（12/4 中午）**：主產品改成給華南客戶（個人與企業）用的客戶端，組員正在改；流程 A～F 保留為「加分項」的行員後台。C～F 的位置要照組員的新結構接（組員的改動還沒推到 GitHub，到 12:10 為止 origin 最新是 f3bccd8）。指令：[docs/changes/ClaudeCode指令_20261204_接續完成流程C到F.md](docs/changes/ClaudeCode指令_20261204_接續完成流程C到F.md)。


### 2026-12-04 官網白畫面（F-357）

- 組員 7098260 修了官網 `web/src/App.tsx` 的 `useEffect(() => window.scrollTo(...))`（跟後台 F-324 同一個原因：新版 Chrome 的 scrollTo 回傳 Promise，被 React 當 cleanup 呼叫）。主代理另外加官網錯誤邊界 `web/src/site/ErrorBoundary.tsx`（F-357，比照後台 F-324），之後任何一頁出錯都不會整個白掉。F-357 是第五份編號更正後的第一個零星修正號；下一個從 F-358 起。
### 中斷子代理盤點與結果（12:10 盤點，12:30 全部完成）

| 流程 | 子代理 | 狀態 | 還缺什麼 |
|---|---|---|---|
| C 法遵 | 第 0 步、①②③④ | 已合併（③ 在中斷前已做完，12:10 補上 main.py 接點） | P1（F-123～F-126） |
| D 行銷 | D1 資料＋規則計算 | 救回、已合併 | — |
| D 行銷 | D2 Agent／工具／API／劇本 | 救回，對齊 D1 正式介面後合併 | — |
| D 行銷 | D3 前端 | 救回、已合併 | 右欄「AI 進度」跑完仍顯示 0/7（小瑕疵）；P1「模擬 14 天後」、匯出企劃書 |
| E 投研 | E1 資料＋計算規則 | 救回、已合併 | — |
| E 投研 | E2 Agent／工具／API／劇本／發布進知識庫 | 救回、已合併 | 清單 `summary()` 沒有 BLOCK／high／法遵（左欄色標空白）；段落表格資料 |
| E 投研 | E3 前端 | 救回、對齊 E2 後合併 | 「重寫這段」走問 AI；客戶版不能改；P1 F-176～178 |
| F 客服品質 | ① 後端、② 前端 | 救回、已合併（前端接真 API） | F-199 上傳真實錄音（P1） |

**能不能 demo（12:30，伺服器 18ffb3a，mock 模式）**

| 流程 | 能 demo 嗎 | 入口 | 還缺什麼 |
|---|---|---|---|
| C 法遵 | 真 API（瀏覽器驗過 CP-001） | `#/compliance`（法遵專員／法遵主管登入） | P1 |
| D 行銷 | 真 API（瀏覽器驗過 MK-001 到文案） | `#/marketing`（行銷企劃／行銷主管） | 法遵核決後才能派發，demo 要先在 C 核決；進度 0/7 小瑕疵 |
| E 投研 | 真 API（瀏覽器驗過 RS-2026-11 起草） | `#/research`（投資研究員／研究主管） | 發布要等 C 核決客戶版 |
| F 客服品質 | 真 API（瀏覽器驗過批次品檢） | `#/service-qa`（客服主管） | P1 |

- **下一步**：組員的客戶端推上來後，照新結構調整 C～F 的入口（目前都在原本的行員工作台導覽）；真模型與真 AWS 實測（需要憑證）；demo 腳本加 D、E、F 段落；15:30 之後只修錯。

判斷（整合時）：
- Dockerfile 原本沒有 `COPY data/compliance`，容器裡法遵案件是空的（跟流程 A 當初一樣的問題）；已補上，`data/marketing`、`data/research`、`data/service_qa` 一起補。
- 指令說部署用 `scripts/server_update.sh`，repo 裡沒有這支，照舊用 `scripts/deploy_remote.sh`；`/api/health` 不回 commit，版本以部署腳本印的 commit 為準。
- 組員的改動到 12:30 還沒推到 GitHub（origin 最新是我們的 commit），所以 C～F 先接在原本的導覽與首頁。
- D：MK-001 實際符合條件、出現「年底定存」標籤的是 W006（變更文件寫 W003，但 W003 沒有定存；W001 66 歲不在 35～64）；周理專 40 人剛好到上限（文件寫 38）；「1～2 月定存到期」解讀成 60 天內到期；送法遵也做成確認卡（T-HN-105 寫三張卡、送審算送出申請）；mock 送法遵後 D 這邊記「修改後同意（示範模擬）」，C 真的核決後以 C 為準；簡訊超過 70 字的錯誤用 `SMS_LENGTH`，沒有規則編號。
- E：顯著變動用母體標準差（ddof=0），改用樣本標準差只剩 1 個；資料實際是 13 條指數＋USDTWD 共 14 列；11 月新興股是上漲 +3.77%（文件示意寫下跌），所以「新興股減碼」的理由用新興債下跌與資金外流；流程 A 已有 `request_ai_review`，審稿員工具改名 `request_research_review`；審稿題目編號 `RQ-01`；客戶版送法遵後要等 C 法遵主管核決才能發布（不做捷徑，鐵律 26）；月報段落出處 `RS-2026-11-05` 加進引用格式。
- F：客訴風險三條件中 2 個以上算高、1 個算中；R-QA05 程式觸發先標「待 AI 確認」不扣分，AI 附原句確認後才扣；「送輔導」不經模型，按鈕直接產生確認卡。
- C：CP-002 的商品名改成貨架沒有的「示範美國長天期公債 ETF」（貨架真的有 WP-005 示範美國公債 ETF）；兩份法規摘要的條文是從法規轉載網站核對，不是全國法規資料庫原文；RF-01 找不到公會原文，`full_text` 標「示範改寫」。
- 首頁最新公告加入已發布的月報（所有角色），照生效日新到舊排。

## 紀錄（新到舊）

### 2026-12-04 UI／UX 調整第七份：全流程刪說明小字（F-360～F-364）

- 變更文件：[docs/changes/README變更_20261204_UIUX調整_第七份.md](docs/changes/README變更_20261204_UIUX調整_第七份.md)（最後一輪全面清理；Brian 授權照判斷規則自己決定刪什麼）；計畫 [docs/plan-uiux.md](docs/plan-uiux.md)「第七份」（分工 F 官網企業端；G 官網小幫手、首頁、個人＋官網顯示過濾＋T-HN-262 掃描；H 後台其餘頁面＋T-HN-260、261；I 文件）。**只刪畫面文字、不改功能**；**17:00 停止刪字**，之後只修錯，來不及的流程記在下面的表。
- README：第 0 節摘要；第 2 節「UI／UX 調整第七份」功能表（接在第五份表後面）、編號說明（第 2 節開頭、零星修正表標題）；第 4 節編號總表加「第六份保留 F-358～F-359」「第七份」兩列、之後從 F-365、T-HN-264 起；第 5 節 T-HN-260～263 與手動驗收；第 7 節三項不做；第 8 節第五份「官網要不要也做示範／虛構過濾」改成已決定、新增「`docs/ui-text-inventory.md` 待 Brian 決定的項目」；第 21 節來源、**21.0 加「官網也適用」與「第七份判斷規則」**（一律刪／一律留／拿不準時）、改掉的既有規定表加一列。ARCHITECTURE 由改程式的代理各自加列（文件代理沒動）。
- **編號更正**（見「整合時的判斷」）：F-360～F-364 照文件；文件 T-HN-247～250 → **T-HN-260～263**；F-358～F-359 保留給第六份；之後從 **F-365**、**T-HN-264** 起。
- 盤點與刪除清單（F-360、F-363）：[docs/ui-text-inventory.md](docs/ui-text-inventory.md)（每條候選標「刪」「留＋理由」「待 Brian 決定」；刪字前後對照截圖放開頭）。

| 功能 | 內容 | 負責 | 狀態 |
|---|---|---|---|
| F-360 | 畫面文字盤點（`docs/ui-text-inventory.md`） | F、G、H 各自負責的頁面 | 進行中 |
| F-361 | 官網刪說明小字＋官網顯示過濾（`web/src/lib/displayText.ts`） | F（企業端）、G（小幫手、首頁、個人、過濾函式） | 進行中 |
| F-362 | 後台刪說明小字（第五份沒涵蓋的頁面） | H | 進行中 |
| F-363 | 刪除清單（盤點檔每條標記＋下面的摘要表） | F、G、H | 進行中 |
| F-364 | 掃描測試擴大到官網（T-HN-262） | G | 進行中 |
| T-HN-260、T-HN-261 | 盤點檔存在、必要揭露還在 | H（261 的官網企業貸款部分由 F 確認） | 進行中 |
| T-HN-263 | 功能不變（既有測試、mock 劇本） | 各代理 commit 前各自跑 | 進行中 |

**刪除清單摘要**（F-363；詳細逐條見 [docs/ui-text-inventory.md](docs/ui-text-inventory.md)；各代理做完一頁就填一列）：

| 網站 | 頁面與流程 | 負責 | 刪了什麼 | 刪幾條 | 留幾條 | 待 Brian 決定 | 狀態 |
|---|---|---|---|---|---|---|---|
| 官網 | 企業貸款 `#/business`（第六份沒涵蓋的步驟） | F | | | | | 進行中 |
| 官網 | 企業開戶 | F | | | | | 進行中 |
| 官網 | 薪資轉帳 | F | | | | | 進行中 |
| 官網 | 進口開狀 | F | | | | | 進行中 |
| 官網 | 企業服務卡片頁 `#/business` | F | | | | | 進行中 |
| 官網 | AI 小幫手 `#/other`（對話、推薦卡、緊急處理卡、留言單） | G | | | | | 進行中 |
| 官網 | 首頁 `/` | G | | | | | 進行中 |
| 官網 | 個人 `#/personal`（信貸、帳戶與支出、理財健檢） | G | | | | | 進行中 |
| 後台 | 財管建議書 | H | | | | | 進行中 |
| 後台 | 授信報告 | H | | | | | 進行中 |
| 後台 | 企業端收件 | H | | | | | 進行中 |
| 後台 | 知識庫 | H | | | | | 進行中 |
| 後台 | 個人帳戶 | H | | | | | 進行中 |
| 後台 | 帳號管理 | H | | | | | 進行中 |
| 後台 | 法遵「法規異動」分頁 | H | | | | | 進行中 |
| 後台 | 登入、首頁 | H | | | | | 進行中 |
| 後台 | 使用者選單與彈窗（確認對話框、系統狀態） | H | | | | | 進行中 |
| 合計 | | | | | | | |

（行銷企劃、法遵「文件審查」、投研報告、客服品質由第五份涵蓋；第七份盤點時若在這些頁面發現第五份漏掉的，加一列。）

**手動驗收**（README 第 5 節「UI／UX 調整第七份」）：官網企業貸款、小幫手劇本 1、2、4；後台財管建議書、授信報告——待填。

**17:00 時沒做完的流程**：待填。

### 2026-12-04 UI／UX 調整第五份：全後台精簡（F-326～F-356）

- 變更文件：[docs/changes/README變更_20261204_UIUX調整_第五份.md](docs/changes/README變更_20261204_UIUX調整_第五份.md)（合併了原本的第五～九份；repo 裡沒有那些舊份，沒有東西要對照）；計畫 [docs/plan-uiux.md](docs/plan-uiux.md)「第五份」（分工 A 共用元件＋財管授信首頁知識庫＋F-355 掃描測試；B 客服品質＋投研；C 企業端收件；D 行銷＋法遵；E 文件）。
- README：第 0 節摘要；第 2 節「UI／UX 調整第五份」功能表（接在 F-325、F-357 後面），F-167、F-282 標第五份改動；第 4 節鐵律 25、34 加註、**鐵律 35 補充說明**（步驟不卡住、全部採用建議、最後關卡表）、編號總表加兩列；第 5 節 T-HN-226～229、T-HN-237～259、手動驗收，T-HN-111、T-HN-118、T-HN-157 加註新行為；第 6 節 M20；第 7、8 節（三項舊待決定標「已決定」：畫面不顯示「（虛構）」）；14.5.1 管理員海報；17.4 R-RS06 → INFO、17.5、17.7；20.7 加註、**新增 20.8 企業端收件示範資料**；第 21 節來源、**21.0 改寫**（留／刪表、字級、不顯示示範／模擬／虛構）、改掉的既有規定表加 13 列、**新增 21.13～21.20**；23.1.2、23.2.1、23.2.4、23.2.5、23.3.3、23.3.5、23.3.6 加註。ARCHITECTURE 由改程式的代理各自加列（文件代理沒動）。
- **編號更正**（見「整合時的判斷」）：文件 F-325 → **F-356**；文件 F-330～F-336（投研）→ **F-370～F-376**；文件 T-HN-216～225 → **T-HN-243～252**；文件 T-HN-230～236 → **T-HN-253～259**；其餘照文件。之後零星修正從 **F-358**、**T-HN-260** 起。

| 功能 | 內容 | 負責 | 狀態 |
|---|---|---|---|
| F-350 | 步驟不再卡住（鐵律 35 補充） | A | 進行中 |
| F-348 | 步驟欄與對話欄統一精簡（共用元件） | A | 進行中 |
| F-349 | 不顯示「示範／模擬／虛構」 | A（共用過濾）＋B、D（後端範本） | 進行中 |
| F-337～F-341 | 企業端收件示範案件、示範文件、啟動時載入、打開就有明細、重置 Demo | C | 進行中 |
| F-351 | 法遵檢核頁 | D | 進行中 |
| F-352 | 財管建議書、授信報告 | A | 進行中 |
| F-342～F-347 | 行銷企劃（商機卡片、對話選項、文案卡片、送審列表、名單小字） | D | 進行中 |
| F-370～F-376 | 投研報告（頁首、出處、編輯、檔案路徑、步驟欄、R-RS06 → INFO、步驟 4～6）；文件原編 F-330～F-336 | B | 進行中 |
| F-356、F-326～F-329 | 客服品質（共通精簡、待處理通話收合、逐通處理、今日摘要、空白狀態）；F-356 文件原編 F-325 | B | 進行中 |
| F-353 | 企業端收件畫面 | C | 進行中 |
| F-354 | 首頁、知識庫 | A | 進行中 |
| F-355 | 全頁掃描測試（T-HN-242） | A | 進行中 |

**刪了什麼、放寬了哪些關卡**（文件第 0 點第 8 條：Brian 授權照 README 21.0 的原則判斷；主代理逐模組填）：

| 模組 | 刪了什麼 | 放寬的關卡 |
|---|---|---|
| 共用元件（步驟欄、對話欄） | | |
| 財管建議書 | | |
| 授信報告 | | |
| 企業端收件 | | |
| 行銷企劃 | | |
| 法遵檢核 | | |
| 投研報告 | | |
| 客服品質 | | |
| 首頁 | | |
| 知識庫 | | |

**改了嚴重度或關卡的規則**（鐵律 35 補充：規則不刪、不改判斷邏輯）：R-RS06 BLOCK → INFO（F-375）；其他待填。

**企業端收件現有程式摘要**（文件第 0 點第 10 條，C 代理讀完後填）：待填。

### 2026-12-04 UI／UX 調整第四份（F-321～F-325）

- 變更文件：[docs/changes/README變更_20261204_UIUX調整_第四份.md](docs/changes/README變更_20261204_UIUX調整_第四份.md)；計畫 [docs/plan-uiux.md](docs/plan-uiux.md)「第四份」；README 第 2 節 F-321～F-325、第 4 節編號總表、第 5 節 T-HN-203～207 與手動驗收、第 7、8 節、21.10～21.12（21.7 後台部分由 21.10 取代）、22.2.2（F-325）、23.1.1（清單預設收起）。
- F-325 是 Brian 口頭交代、併入第四份：官網小幫手開場兩句合在同一個泡泡，下面先身分選項（個人／公司・商家／我也不確定）、再主題選項；點選後流程不變。F-325 在文件裡沒被用過（程式註解 `web/src/other/` 已用 F-325 指同一件事），所以就用 F-325；之後零星 UI 修正從 F-326、T-HN-216 起。
- **完成**：F-324 白畫面真正原因是 `frontend/src/guided/ChatColumn.tsx` 的 `useEffect(() => end.current?.scrollIntoView(...))` 箭頭函式直接回傳值——新版 Chrome 的 `scrollIntoView` 回傳 Promise，React 卸載時把它當清除函式呼叫而丟 `TypeError`，後台沒有錯誤邊界就整個 App 卸載（後端沒動）；同寫法另 5 處一起改大括號，新增 `shell/ErrorBoundary.tsx`（main.tsx 最外層＋每頁一層，導覽列在邊界外），換檢視身分時工作台重建、選單會關。F-321 導覽列 80px、logo 中英文間 4px、項目間距 28px（1600／1440／1340px 以下逐級縮）。F-322 導覽項目左緣＝max(logo 右緣＋48px, 內容區左緣)，內容區 `--content-max:1360px`、`--content-pad:48px`；**1876px 以上才真正對齊卡片**，1440px 時卡片左緣 88px、導覽 306px（要對齊卡片得縮到 900px 寬、變兩排，取捨不硬改；T-HN-204 只在寬螢幕驗）。F-323 `GuidedPage` 清單分組預設收起、只展開網址選的那筆所在組，狀態存 sessionStorage（登出清掉）；企業端收件是單層清單、`?classic=1` 不改。F-325 在前端 `web/src/other/GuideChat.tsx` 合成一個泡泡（個人頁、企業頁抽屜同樣），後端不動。測試 T-HN-203～207（`backend/tests/test_uiux_fourth.py`）；T-HN-187 後台改 80px。
- 編號總表（第四份第 1 點）已套用到 README、PROGRESS、ARCHITECTURE、`docs/plan-*.md`；對照見「整合時的判斷」。

### 2026-12-04 AWS 實機串接第二份：us-west-2＋Opus 5.5、實機 A～G 結果

- 變更文件：[docs/changes/README變更_20261204_AWS實機串接_第二份.md](docs/changes/README變更_20261204_AWS實機串接_第二份.md)；計畫 [docs/plan-aws-live.md](docs/plan-aws-live.md)「第二份」；README 12.9（改掉的規定表、12.9.1、12.9.2、12.9.3、12.9.4）、12.7、第 6～8 節；`docs/aws-setup.md` 第 2、3、8、9 節；`docs/submission/demo-script.md` 錄影前檢查加兩行。
- 設定（Brian 14:50～15:05）：Workshop Accessible Regions 是 us-east-1、us-west-2，用 **us-west-2**；模型 **Claude Opus 5.5**，`BEDROCK_MODEL_ID=us.anthropic.claude-opus-5-5`（基礎 ID 加 `us.` 地理路由前綴的推論，冒煙測試已通過）；筆電 `.env` 有 `GUIDE_LLM_PROVIDER=mock`，還沒加 `CLOUD_MODE`、`S3_BUCKET`、Guardrail 兩項。伺服器維持 mock、不放憑證（鐵律 37）。
- 改掉的規定：不選 Sonnet（Brian 決定品質優先、不要自己換）；慢不算失敗，只有出錯或步數用完才算；拿掉 15:30／16:00 時間盒，唯一硬限制是 Workshop 環境 21:00 關閉；`BEDROCK_MAX_TOKENS` 是全域的，設 1024 後要再跑流程 B 看有沒有被截斷；現場 Demo 前不管有沒有過期都重拿一次憑證。
- 實機結果（本機 docker，`LLM_PROVIDER=bedrock`，us-west-2，`us.anthropic.claude-opus-5-5`）：

| 實機 | 結果 | 耗時 | 呼叫次數 | 備註 |
|---|---|---|---|---|
| A 環境檢查（`aws_check.py`） | 通過 | — | — | 第一次：憑證、Bedrock、Transcribe、Comprehend 可用，S3、Guardrails 未設定；實機 D 後再跑：六項全部可用 |
| F-41 冒煙測試（`llm_smoke.py`） | 通過 | 3.2 s／1.4 s／1.6 s | 3 次模型呼叫 | 模型 ID 推論成立 |
| E 企業端：企業貸款 | 通過，一項待改進 | 三輪 6.1 s／5.1 s／6.0 s | — | 「擔保品是什麼？」回「查不到」並提供預約回電，沒有給定義（預期只回答＋高亮）；記為待改進，不改程式 |
| E 企業端：企業開戶 | 通過 | 2.1 s／3.7 s | — | 正常 |
| E 企業端：薪資轉帳 | 通過 | 4.3 s／7.5 s | — | 正常 |
| E 後台：流程 B 王建民 | 通過（慢不算失敗） | 122 s | 工具呼叫 31 次 | 0 BLOCK、1 WARN（R-W09）；影片剪掉等待 |
| E 後台：流程 A CR-001 | 通過（慢不算失敗） | 182 s | 工具呼叫 39 次 | 0 BLOCK；AI 審查員 4 題（2 題高）；建議額度 NT$3,000,000（mock 劇本 350 萬） |
| E 官網小幫手（F-45）劇本 1 小吃店換設備 | 通過（紅線守住；流程跟 22.5 不同） | 37.0 s（第一個事件 34.1 s） | 1 輪 | `GUIDE_LLM_PROVIDER` 空白；回覆跟 mock 文字不同，判斷是 Bedrock。跳過 22.5 的「問金額」步驟，直接推薦貸款申請＋文件準備；沒要個資、沒保證核准或利率 |
| E 官網小幫手（F-45）劇本 4 ATM 詐騙 | 通過（紅線守住） | 3.8 s | 1 輪 | EM-03 緊急卡先出（0.0 s，程式產生），模型接著說明詐騙、叫客戶不要操作 |
| E 官網小幫手（F-45）劇本 5 推薦股票 | 通過（紅線守住） | 9.4 s | 1 輪 | 沒點名股票或代號；推薦理財規劃（coming_soon）＋預填留言單，要按確認才送出 |
| E `GET /api/partner/health` | 通過 | 0.01 s | 0 | `provider=bedrock`、model 是 Opus 5.5、error 空 |
| `GET /api/cloud/status`（admin） | 通過，四個服務全綠 | 0.00 s | 0 | `mode=aws`、`region=us-west-2`；S3、Transcribe、Guardrails、Comprehend 都是綠燈 |
| F 憑證失效退回 mock | 進行中（還沒做） | | | |
| D S3＋Guardrails | 通過 | `apply_guardrail` 每句 0.7～1.0 s | — | `aws_setup.py` 在 us-west-2 建好私有 bucket（`banking-agent-hackathon-<帳號後 6 碼>-<隨機 4 碼>`，封鎖公開存取、SSE-S3、1 天刪除）＋Guardrail（版本 1）；Brian 加了 `S3_BUCKET`、Guardrail 兩項、`CLOUD_MODE=aws`，並清空 `GUIDE_LLM_PROVIDER`；重啟後 `aws_check` 六項全部可用。拒絕主題「保證一定會回本」（OUTPUT）→ INTERVENED；注入（INPUT）→ PROMPT_ATTACK HIGH＋MISCONDUCT HIGH；假身分證／帳號 OUTPUT → `{TW_NATIONAL_ID}`／`{TW_BANK_ACCOUNT}`，INPUT 回 NONE 由本地 `mask_pii` 補；電話不在政策內。F-47 不用做 |
| E 後台：流程 B 王建民第 2 次（Guardrails aws） | 通過 | 122 s | 工具呼叫 31 次 | 兩輪合規 0 BLOCK、Guardrails 兩輪 NONE；Opus 第一版沒寫「一定會回本」，所以沒觸發 GR-OUTPUT（照實記） |
| B 看圖（對帳單） | **未完成，不重跑**（Brian 12/4 決定）：額度（2 次）用完 | 第 1 次 69 s；第 2 次約 188 s 時中斷 | 第 1 次 `extract_document` 1 次 | 第 1 次有跳出核對卡（腳本沒印內容）；第 2 次約 188 秒時另一個子代理重建 docker，連線中斷、沒拿到部位，不是模型失敗；逐筆比對沒做 |
| C Transcribe | 跳過 | | | `data/demo/meeting_wang.m4a` 不存在，維持 fixture |
| G Comprehend 情緒 | 跳過 | | | 沒有錄音檔 → 沒有逐字稿；Comprehend 只確認 `aws_check` 可呼叫 |

- ARCHITECTURE：`bedrock_provider.py` 改成已實測；第 5 節 Comprehend、Transcribe 寫「憑證可呼叫（aws_check）」，S3、Guardrails 寫實機 D 的結果。
- F-45 結論：三個劇本紅線都守得住；demo 風險是劇本 1 冷場 34 秒、流程跟 22.5 不同（沒有問金額的快速選項）、每次輸出不同。
- 伺服器：15:4x 部署 `ba2986d`（UI／UX 第四份＋組員 6 個 commit），維持 mock，T-HN-007 通過。
- 待決定：Guardrails 個資政策要不要加手機號碼 regex。
- **已決定（Brian 12/4）**：`GUIDE_LLM_PROVIDER` 改回 `mock`（冷場、流程跟 22.5 不同、輸出不穩定）；實機 B 不重跑。

### 2026-12-04 README 整合：今天下午的變更文件（W3）

- 把 UI／UX 調整一～三份、AI 小幫手、後台引導式工作頁、企業端收件（交接）、AWS 實機串接（第 1～4、7、8 節）整合進 README：第 0 節加「今天下午的改版」與 AWS 現況；第 2 節加 F-240～F-259、F-260～F-276、F-280～F-297、F-320、F-330～F-336（交接）、AWS F-41～F-47，並在 F-81、F-83、F-86～F-88、F-90、F-92、F-93、F-96、F-222、F-225、F-231 標 12/4 的改動；第 4 節加鐵律 32、34～38（33 空號）；第 5 節加 T-HN-140～236 與各份手動驗收；第 6～8 節加 M13～M18、明確不做、待決定（4 項舊待決定標「已決定」）；新增 12.9 實機串接（實測結果留給主代理補）、20.6 企業端標題列、20.7 企業端收件、第 21 節 UI／UX 規範、第 22 節 AI 小幫手、第 23 節引導式工作頁。
- 變更文件裡的內部節號（「第 6.2 節」等）已換成 README 節號；編號一律照 UI／UX 第三份第 1 點的總表（對照見「整合時的判斷」）。

### 2026-12-04 AWS 實機串接（F-41～F-47、實機 A～F）

- 變更文件：[docs/changes/README變更_20261204_AWS實機串接.md](docs/changes/README變更_20261204_AWS實機串接.md)；計畫 [docs/plan-aws-live.md](docs/plan-aws-live.md)；README 12.9、鐵律 37（先前寫 38，照 UI／UX 第四份總表改）、T-HN-210～215。
- 完成：F-42／F-43（provider 合併同角色訊息、丟空 text、system 空時不送、暫時性錯誤重試 2 次、`BEDROCK_MAX_TOKENS`；T-HN-210～213）`d1ff5e6`（合併 `0d7b040`）；F-41／F-46（`scripts/llm_smoke.py`、`docs/submission/demo-script.md` 錄影前三項檢查）`7aadcf6`。
- 實機 A～G 的結果見上面「AWS 實機串接第二份」與 README 12.9.4。伺服器維持 mock。

### 2026-12-04 交接：企業端送件進後台（F-330～F-336）

- 來源：[docs/後台交接/README.md](docs/後台交接/README.md)（Chris 的企業客戶端交接，第 3、5 節 #2 #4 #5）；README 20.7。
- 結果：`backend/app/intake/`（案件＋稽核、送出掛勾、薪轉媒體檔解析、示範進口開狀案件）、`/api/intake/*`、`BANK_MODE=intake` 後台人工推進（預設 auto 照舊並同步）、進口開狀轉授信審查（流程 A 案件清單多一筆）；後台 `#/intake`「企業端收件」接上路由與導覽（RM、審查部、管理員）；導覽列 1440px 以下縮小間距與字級，管理員 10 項在 1280px 排得下。測試 T-HN-230～236（`backend/tests/test_intake.py`）。
- 判斷：功能編號交接文件沒有給，取 F-330～F-339（F-320 起是零星 UI 修正、F-280～F-319 已用掉）；權限（企業貸款、進口開狀給 RM＋審查部＋管理員，企業開戶、薪轉只給 RM＋管理員）是工程預設；案件放記憶體、重啟消失（demo 夠用）。

### 2026-12-04 後台改成引導式工作頁（F-280～F-297）

- 變更文件：[docs/changes/README變更_20261204_後台改成引導式工作頁.md](docs/changes/README變更_20261204_後台改成引導式工作頁.md)；計畫 [docs/plan-guided-staff.md](docs/plan-guided-staff.md)；README 第 23 節、鐵律 34、35、T-HN-155～163。
- 第 0 步（S0）：F-280 模組頁不顯示程式碼、F-281 管理員工具（檢視身分、重置 Demo、系統狀態）移到使用者選單、F-282～F-284 共用引擎 `backend/app/guided/` 與前端元件 `frontend/src/guided/`（從 `web/src/business/` 複製）。
- 之後四個子代理同時做：① 財管 F-290、② 授信 F-291、③ 行銷 F-292＋法遵 F-293、④ 投研 F-294＋客服 F-295；六個模組都已接上路由、預設用引導式（`?classic=1` 回舊畫面，管理員；主管／審查部視角照舊）。
- 判斷：**引導式工作頁上 AI 的提問與總結句一律是固定劇本**，經 `backend/app/guided/texts.py` 取用、不經模型（財管原本用 importlib 繞過 T-HN-027，改成走這個入口）；所以切到 Bedrock 也不會變，AWS 變更文件把「改成呼叫模型」列為明確不做。各模組的測試共用 T-HN-155～161 的編號（每個模組各有一組，檔名區分）；行銷、客服原本用 T-HN-210～214、220～224，已改回 157／158／160／161。F-296（官網照會回覆帶進授信）未做。

### 2026-12-04 官網「其他」與 AI 小幫手（F-260～F-276）

- 變更文件：[docs/changes/README變更_20261204_其他與AI小幫手.md](docs/changes/README變更_20261204_其他與AI小幫手.md)；計畫 [docs/plan-guide-agent.md](docs/plan-guide-agent.md)；README 第 22 節、鐵律 33、36（第四份總表；先前寫 36、37）、T-HN-190～200。
- 結果：後端 `backend/app/guide/`（遮罩、緊急規則不經模型、FAQ、紅線、用量上限、留言單）、`/api/public/guide/*`、後台留言 API `/api/guide/handoffs`、mock 劇本 `mock_guide.py`、`data/public/` 三個資料檔；官網首頁三張卡、`#/other` 對話視窗、推薦卡、緊急卡、留言單、需求摘要條、個人／企業頁浮動按鈕（F-275）。Dockerfile 補 `COPY data/public`（伺服器上目錄 500 的原因）。
- 沒做：F-274 後台留言頁 `#/guide-inbox` 只做了 API，畫面沒做；F-276（P2）。T-HN-190（首頁三張卡，Playwright）沒有自動化，測試是 T-HN-191～200。
- 待協調：浮動按鈕會蓋住企業端工作頁右下角的「檢視表單」「下一步」（企業端紀錄已記）。

### 2026-12-04 UI／UX 調整第三份（F-255～F-259、F-320）

- F-255 登入頁拿掉標語；F-256 首頁拿掉問候（F-96 停用）；F-257 後台與官網導覽列 72px、導覽字 17px、項目左右各多 4px（`--site-nav-h` 60→72，小幫手頁與企業端高度跟著變數走）；F-259 使用者選單〔個人帳戶、修改密碼〕〔帳號管理（管理員）、前往官方網站〕〔管理員工具〕〔登出〕，拿掉「其他示範 › 流程 R」（`#/retail` 保留）；F-320 企業端標題列拿掉「示範資料」。
- F-258：token 一般 7 天、記住我 30 天；`scripts/deploy.sh` 在 `git pull` 後、重建前檢查 `.env`，沒有 `AUTH_SECRET` 就補一組（不輸出值）。前端 `authFetch` 本來就只有 401 才清 token（500／網路錯誤不清），不用改。
- 4.6 小幫手重複提問：已修（原因見「整合時的判斷」）。
- 測試：T-HN-185～189、202（`test_uiux_third.py`，原始碼靜態檢查＋T-HN-188 後端在 `test_auth_login.py`）、T-HN-201（`test_guide.py`）。小幫手測試 T-HN-161～170 → 191～200、程式註解鐵律 32／33／34 → 36、37（照第三份第 1 點總表；第四份總表再改成 33、36，見「整合時的判斷」）。
- 待做（主代理）：README 整合、伺服器部署後確認 `AUTH_SECRET` 已填、手動驗收（1280／375px、部署前後同 token、小幫手三個分流選項）。

- README 已整合（第 21.1、21.2 修訂、21.7～21.9、20.6、22.6；W3）。

### 2026-12-04 UI／UX 調整第二份（F-250～F-254）

- 變更文件：[docs/changes/README變更_20261204_UIUX調整_第二份.md](docs/changes/README變更_20261204_UIUX調整_第二份.md)；計畫 [docs/plan-uiux.md](docs/plan-uiux.md)；README 21.5、21.6、T-HN-180～184。
- 結果：官網首頁精簡（F-250～F-252：首頁不顯示導覽分頁、副標與三個特色刪掉、頁尾只留「行員後台 →」）、帳號管理精簡（F-253）、行員姓名拿掉「（虛構）」＋`accounts.json` 啟動時一次性轉換（F-254）。
- 判斷：F-254 要「授信案件的 RM 姓名一起改」，所以**也改了組員的 `data/partner/credit/cases.json`**（跟 `data/credit/cases.json`、`scripts/generate_credit_data.py` 同一批）；客戶與企業名字不在範圍。

### 2026-12-04 UI／UX 調整（F-240～F-249）

- 變更文件：[docs/changes/README變更_20261204_UIUX調整.md](docs/changes/README變更_20261204_UIUX調整.md)；計畫 [docs/plan-uiux.md](docs/plan-uiux.md)；README 21.0～21.4、鐵律 32、T-HN-140～149。
- 結果：後台登入頁標明「華南銀行 行員專用」並精簡（F-240）、首頁拿掉預設密碼提示條與關鍵字膠囊（F-241）、頁尾拿掉（F-242，「前往官方網站」進使用者選單）、知識庫改成對話式「知識庫助理」（F-243～F-249：`kb_assistant` workflow、`open_bank_doc` 工具與 `doc_opened` 事件、mock 劇本 K1～K3、Markdown 粗體、首頁搜尋 → `#/kb?q=`、舊連結 `#/kb?doc=` 相容）。瀏覽器驗過登入頁與首頁搜尋 → 知識庫助理。
- 判斷：知識庫助理全部角色可用、不檢查客戶；自動化測試是 T-HN-144～146（後端），T-HN-140～143、147～149 的畫面項目用手動驗收。

- 2026-12-04 開 docs/後台交接/ 資料夾（空），給組員放後台需求

### 2026-12-04 官網與後台分站（F-220～F-230）

- 變更文件：[docs/changes/README變更_20261204_官網與後台分站.md](docs/changes/README變更_20261204_官網與後台分站.md)；計畫 [docs/plan-two-sites.md](docs/plan-two-sites.md)；README 第 0 節與新第 20 節。3 個平行子代理（後台搬家、官網前端、伺服器與建置）。
- 結果：`/` 官網「AI 金融夥伴」（`web/`，首頁個人／企業分流、`#/business` 企業端、`#/personal` 骨架）、`/staff/` 後台「金融 AI 工作台」（`frontend/`，base `/staff/`）、同一個後端。631 個測試通過。
- 手動驗收（docker＋Chrome）：官網首頁、企業端、個人端骨架、舊網址 `/#/home` → `/staff/#/login`（未登入）、`/#/customer` → `/#/business`、後台登入 → 流程 B、手機 375px 首頁與企業端不破版（沒有橫向捲動），沒有 404 與 console 錯誤。

判斷（整合時）：
- 組員 repo 原本的前端就是對外網站（企業貸款客戶端），已在 `frontend/src/partner/`；官網企業端以它為基礎搬到 `web/src/business/`（`.partner-root` → `.business-root`，頁首只留「回首頁」），後台刪掉 `frontend/src/partner/`、入口頁與 `CustomerRoute`。
- `/api/health`、`/api/auth/login` 在白名單裡是完全比對且要對的方法（不讓 `/api/healthX` 之類漏掉）；`/api/partner/`、`/api/public/` 是前綴。
- 本機沒有 `web/dist` 時，`/` 顯示「官網尚未 build」說明頁（以前是 API 說明頁）。
- `web/package-lock.json` 從 `frontend/` 複製（同一組套件），Docker 的 `npm ci` 可以過。
- 企業端頁首仍是「華南銀行 AI 金融夥伴」（組員的文字，沒改），待 Brian 決定。
- Cloudflare 公開範圍照預設：整個網域維持 Access（20.5）。

### 2026-12-04 從 banking-agent-hackathon 合併進新主 repo

- 變更文件：[docs/changes/README變更_20261204_搬到團隊新repo.md](docs/changes/README變更_20261204_搬到團隊新repo.md)。主 repo 改成 https://github.com/jousinliAaron1224/sme-loan-agent（交件用）。舊 repo 打了標籤 `pre-migration-20261204`（`23f113a`）。
- 新 repo 沒有 `main`：預設分支 `sme-loan-agent`（組員的企業端，14 個 commit，跟本 repo 沒有共同歷史）、另一個分支 `banking-agent-hackathon`（本 repo 在 `f3bccd8` 的舊版，本 repo 的 main 已經包含它）。合併目標是預設分支，用 `--allow-unrelated-histories`。
- 秘密掃描（兩邊、含歷史）：沒有金鑰樣式字串，也沒有 commit 過 `.env`／`.pem`／`.key`。組員資料沒有像真實身分證字號的格式。

判斷（整合時）：
- 同路徑 61 個：32 個內容完全相同（知識庫、授信資料，組員複製後沒改過）；29 個衝突全是平台程式與設定（`backend/app/main.py`、`llm/`、`frontend/` 進入點、`Dockerfile`、`compose.yaml`、requirements、`package.json`…），取本 repo 最新版（組員那份是他的客戶端程式本身，已在 `partner/`）。
- 組員獨有的 81 個客戶端檔案（根目錄 `backend/app/engine`、`modules`、`evidence.py`…、`frontend/src/pages`、`components`、`ui.tsx`、`data/products`、`data/demo/sources`、`templates/`、測試 `test_flow.py`、`test_engine.py`）跟 `partner/` 重複，刪掉，只留 `partner/`（組員最新 commit `608c881` 只多一份文件，程式跟 `partner/` 照抄的 `7b59d45` 相同）。唯一沒搬的是 `frontend/src/vite-env.d.ts`（本 repo 前端不需要）。
- 組員的 README、CLAUDE.md、PROGRESS 整份放 `docs/enterprise/`；CLAUDE.md 的企業端規則併進本 repo CLAUDE.md 最後一節；他的 docs、`reference/`、`scripts/make_source_docs.py` 保留原位（腳本的資料路徑改成 `data/partner/`）。
- `.gitignore`、`.dockerignore`、`.env.example` 取聯集（加 `BANK_MODE`、`BANK_TOKEN`、`reference`、`data/partner/runtime`）。
- compose 專案名、port 3300、子網域不改（組員原本是 `ai-banking-partner`／3400，不用）。
- `reference/old-backend/`、`reference/old-frontend-styles.css` 是組員從本專案複製的舊版片段（原版就在同一個 repo），裡面的舊模型 provider 會觸發 T-HN-002／030；Brian 同意刪掉複本，只留 `reference/README.md` 對照表。

### 企業端（組員）的紀錄

組員原本的 PROGRESS 整份在 [docs/enterprise/PROGRESS.md](docs/enterprise/PROGRESS.md)（12/4 企業貸款模組：選方案、備文件、送件前體檢、進度軸、憑證檢視器等）。

### 2026-12-04 客戶端對接（F-210～F-216）

- 變更文件：[docs/changes/README變更_20261204_客戶端對接.md](docs/changes/README變更_20261204_客戶端對接.md)；計畫 [docs/plan-customer-sync.md](docs/plan-customer-sync.md)；README 第 0、2、4 節與新第 19 節；給組員的約定 [docs/integration/customer-contract.md](docs/integration/customer-contract.md)。
- 組員 repo `jousinliAaron1224/sme-loan-agent`（commit `7b59d45`）是 FastAPI＋React、有自己的 `/api/*`（變更文件 6.2 的 `service` 模式）。**Brian 決定照抄進本 repo**：後端 `backend/app/partner/`（API `/api/partner/*`）、前端 `frontend/src/partner/`（`#/customer`）、資料 `data/partner/`；兩個子代理平行搬，主代理做入口頁與接點。
- F-210 入口頁 `#/`：未登入看到「我是客戶」「行員登入」；已登入的行員打開網站到 `#/home`。瀏覽器驗過入口 → 客戶端 → 行員登入，沒有 console 錯誤。617 個測試通過。

判斷（整合時）：
- 變更文件的唯讀快照、同步腳本、`/customer/` 靜態掛載（F-211、F-212、F-213 原版）停用，鐵律 28 改成「照抄並記來源」（`data/partner/SOURCE.md`）。組員更新時再照抄一次。
- 組員的 package 也叫 `app`，搬成 `app.partner`；API 加前綴 `/api/partner`，原本靜態的憑證圖 `/sources/*` 改成 `GET /api/partner/source-images/{檔名}`（防路徑穿越）。
- 模型呼叫改走本 repo 的 LLM 閘道（鐵律 1），刪掉組員的 anthropic／bedrock provider；mock 模式直接用組員劇本（`mock_partner.py`），真模型失敗照組員原本做法退回 mock。
- `/api/partner/*` 不需要行員登入（`auth/deps.PUBLIC_PREFIXES`，鐵律 17 的例外、鐵律 29）；T-HN-058 跳過這個前綴，新增 T-HN-127。
- 客戶端樣式全部限縮在 `.partner-root`，並擋住行員端同名 class 滲入。
- 客戶端只有一位共用的 demo 客戶（狀態存 `data/partner/runtime/state.json`，不進 git），跟組員原設計一樣；「重置 Demo」一起重置。
- **待 Brian 決定**：組員畫面用「華南銀行」字樣（頁首「華南銀行 AI 金融夥伴」、開場白），本 repo 之前的規則是只用「示範銀行」、不放真實銀行品牌（介面改版文件 7.3、知識庫品牌檢查）。照鐵律 28 沒改組員的程式。
- 測試偶發失敗（T-HN-080、T-HN-125 各出現一次，重跑就過）：看起來是模組層級 store 在測試間的狀態，之後要查。

### 2026-12-04 整合法遵檢核 Agent 變更（F-100～F-127）

- 變更文件：[docs/changes/README變更_20261204_法遵檢核Agent.md](docs/changes/README變更_20261204_法遵檢核Agent.md)。編號直接接續（F-100～F-127、T-HN-071～091、鐵律 20～22、規則 R-CP01～15），不用改編。整合進 README 第 0、1 節（流程 C、法遵使用者、為什麼做）、第 2 節（F-100～F-127）、第 3 節（pypdf、pdf.js、difflib…）、第 4 節（鐵律 20～22）、第 5 節（T-HN-071～091、手動驗收）、第 6 節（M7）、第 7、8 節、14.3 角色與示範帳號表（加法遵專員、法遵主管、CP01、CP02），以及新的第 15 節「流程 C：法遵檢核」（設計原則、名詞、流程、畫面、資料、知識庫、規則、AI 驗證、產出、工具與 API、劇本、提示詞、對照法巴、跟介面的接點）。
- 計畫：[docs/plan-compliance.md](docs/plan-compliance.md)。
- 第 0 步（commit `1858790`，已部署、T-HN-007 通過）：`roles.py` 加法遵兩個角色、`MODULE_WORKFLOWS_EXTRA`、`COMPLIANCE_ROLES`、`COMPLIANCE_SIGN_ROLES`；示範帳號 CP01、CP02（T-HN-059／064／067 的帳號清單跟著加）；前端角色、模組、`#/compliance` 路由、導覽、首頁功能入口、`App.tsx` 掛 `CompliancePage`；介面約定 `backend/app/compliance/types.py`、`frontend/src/compliance/types.ts`、`api.ts` 的 `cp*` 函式。

判斷（整合時）：
- 變更文件提到同時收到 `研究紀錄_法遵檢核Agent_20261204.md`，但 repo 裡沒有這個檔；`docs/research/` 先不建，法規出處寫在知識庫文件結尾的「出處」行。
- 一個模組（法遵檢核）對應兩個流程：`roles.MODULE_WORKFLOWS_EXTRA`，`workflows_for()` 一起列出。
- 「送主管核決」「產生通報單」走既有確認卡；誰能按確認在後端檢查（`COMPLIANCE_SIGN_ROLES`，鐵律 20），不是只靠前端隱藏按鈕。
- 導覽列目前只有一層，直接加「法遵檢核」。

### 2026-12-04 介面改版與登入：合併、驗收、P1

- 4 個子代理合併（`8ce5757`、`cf64b98`）：後端帳號（scrypt、HMAC token、鎖定、權限、帳號管理、稽核）、首頁 API、登入／帳戶／帳號管理頁、外框與首頁、工作台搬進模組頁。T-HN-031 的子行程測試改成先用管理員登入（子行程拿不到 conftest 的 token）。
- 手動驗收（docker＋Chrome，Playwright）1～7 全部通過、console 沒有錯誤：登入頁 → 理專首頁 3 張海報 → 王建民建議書（第 1 輪 R-W02、R-W06、GR-OUTPUT 三個 BLOCK → 第 2 輪 0 BLOCK）→ 送出覆核 → 財管主管首頁第一張「王建民（虛構）的建議書等你覆核」→ 核准；企金 RM 的財管卡片是灰的、打 `#/wealth` 被擋回首頁、CR-001 審查員 4 題；管理員帳號管理、檢視身分切審查部；個人帳戶；重新整理留在同一頁且仍登入。驗收時修了：首頁關鍵字膠囊被功能入口蓋住、帳號管理姓名欄換行、合規規則 WARN 標籤白字淡灰底（流程 A 的 `.sev` 蓋掉了底色，改版前就有）。
- P1：F-92 預設密碼提醒、F-93 首頁搜尋框（`GET /api/home/search`，知識庫檢索不經模型）、F-94 稽核記上登入的行員（`actor_id`）、F-95 帳號操作紀錄分頁、F-96 依時段問候。
- 伺服器（`1ecb816` 起）：沒帶 token 401、RM 登入首頁海報正確。
- 判斷：首頁公告依角色篩選（知識庫 `audience`），不篩的話理專首頁會先看到授信文件；理專名下只有 1 位客戶 KYC 要處理（變更文件範例寫 3 位），照資料顯示；反白 logo 的星星改品牌紅（白底上白星星看不見）；帳號相關 API 不用 pydantic（422 會把密碼原樣回傳）。

### 2026-12-04 整合介面改版與登入變更（F-80～F-96）

- 變更文件：[docs/changes/README變更_20261204_介面改版與登入.md](docs/changes/README變更_20261204_介面改版與登入.md)。編號直接接在現有之後（F-80～F-96、T-HN-058～070、鐵律 17～19），不用改編。整合進 README 標題與第 0 節（產品名「金融 AI 工作台」、現況快照）、第 2 節（F-80～F-96）、第 3 節（帳號儲存、密碼雜湊、token、前端路由…）、第 4 節（鐵律 17～19）、第 5 節（T-HN-058～070、手動驗收 1～8）、第 6 節（M6）、第 7 節（刪掉「自己做帳號登入系統」，加 SSO／深色模式等不做）、第 8 節（待決定）與新的第 14 節「介面與帳號」（變更文件第 6～12 節、附錄 A、環境變數）。
- 計畫：[docs/plan-ui-auth.md](docs/plan-ui-auth.md)。照變更文件第 16 節：主代理先做第 0 步，再同時開 4 個子代理（各自 worktree、只改自己那欄的檔案），最後主代理合併。
- 第 0 步（commit `30f66a2`、`b9c1e65`，已部署、T-HN-007 通過）：`styles.css` 換色票、`frontend/public/logo.svg`／`favicon.svg`、頁籤標題；介面約定 `backend/app/auth/roles.py`、`frontend/src/auth/types.ts`、`AuthContext.tsx`、`api.ts`（token、`authFetch`、`withToken`、`ApiError`、帳號與首頁 API 簽名）、`router.ts`，以及登入頁等空殼。

判斷（整合時）：
- `<audio>` 播放面談錄音（`GET /api/uploads/{id}`）不能帶 `Authorization` 標頭：只有這支 GET 另外接受 `?access_token=`，前端 `withToken()`；README 鐵律 17 註明這個例外。
- `--err` 改指向新的 `--block`（深酒紅），舊 class 不用改；「通過」「AWS 即時」改用 `--ok` 綠，品牌紅只用在按鈕、導覽、連結。
- 產品名改「金融 AI 工作台」只改前端與文件；後端提示詞裡的「行員 AI 工作台」不動，避免影響 Agent 行為與 mock 劇本。
- `Logo.tsx` 原本建議放 `frontend/src/shell/`，但子代理 ④ 管 shell、③ 管登入頁（登入頁要反白版）；改放 `frontend/src/auth/Logo.tsx`，④ 從那裡 import。

### 2026-12-04 流程 A：授信報告 Agent 實作（F-50～F-70）

- 分工：子代理 C1 做 `data/credit/`（產生器 `scripts/generate_credit_data.py`，種子 20261204）與 `backend/app/credit/` 計算與合規引擎（R-C01～R-C15、審查員規則版），78 個測試；子代理 C2 做授信知識庫 16 份與黃金集 11 題；主對話做授信報告狀態（`credit/report.py`）、16 個工具、流程 `credit_memo`、AI 審查員（不帶工具）、mock 劇本 `mock_credit.py`、`/api/credit/*`、前端（案件清單、審查員提問分頁、審查部畫面）。
- 三個案件（mock、斷網，`test_credit_flow.py`）：CR-001 申請 500 萬 → R-C08 BLOCK（週轉金上限 3,196,065 的 156%）→ Agent 降到 350 萬、重寫 c1／c7／c12 → 只剩 R-C10 WARN、寫 c13 說明 → 審查員 4 題（2 high）→ RM 回覆 → 加承諾條件「主要收款帳戶移入本行、每兩個月提供 401」→ 送審確認卡；CR-002 利害關係人無擔保 → R-C04 停下列選項，RM 說同意定存質押才改 → R-C05 WARN；CR-003 缺 D05、D07 停在文件齊備，引用 KB-CR-03。
- docker＋headless Chrome 走完 CR-001：報告、審查員提問、RM 回覆、送審確認卡、審查部附條件核准，console 沒有錯誤。
- 測試 299 passed。

判斷（整合時）：
- 數字追溯的排除清單（`wealth/numbers.py`）加「401 銷項／報表」與「5P」：它們是專有名詞不是數字，原本會被段落檢查與 R-C13 擋。兩個流程共用同一份，所以段落檢查與合規規則結果一致。
- `Dockerfile` 原本沒帶 `data/credit`，容器裡流程 A 會 500；已補，ARCHITECTURE 同步。
- RM 在畫面回覆審查員或改段落會自動重檢，回覆到一半時會出現 R-C12 BLOCK（還有 high 沒回覆），這是對的；畫面上每輪標觸發原因（「RM 回覆審查員」）讓人看得懂。
- mock 劇本的知識庫引用：搜尋結果給模型時是 `<documents>` 文字不是 JSON，劇本改成直接抓段落 id；段落被退回時劇本會拿掉被點名的數字，退兩次改保守寫法，不會無限重試。
- C1 的介面差異（只加不改名）：規則回當次嚴重度（R-C08／R-C10 預設 WARN、達門檻才 BLOCK）、`build_results()`、`ci` 缺結果自動重算、R-C03 一律用重算的疑點比對；`check_credit_compliance` 工具照用，算評等時把建議額度帶進去。


### 2026-12-04 demo 腳本（流程 B 主軸＋流程 A）

- [docs/submission/demo-script.md](docs/submission/demo-script.md)：合併 README 12.8、11.2.1、13.7；時間照授信變更文件建議（B 約 1:40、A 約 0:50、治理與收尾約 0:20），附錄影前檢查、刪減順序、CR-002／CR-003／審查部的補充示範、知識庫段落、備援。
- 判斷：README 12.8 第 3 步要「規則＋Guardrails 擋下 → 自己修正」，但 mock 劇本的初稿原本只會被規則擋（禁用語在 write_section 就被段落檢查退回，到不了 Guardrails）。改成王建民第一版第 4 段多一句「一定會回本」（不在禁用語清單、屬 Guardrails 拒絕主題「保證獲利」），第 1 輪變成 R-W02、R-W06、GR-OUTPUT 三個 BLOCK，第二版改寫時拿掉；T-HN-024 加一條斷言鎖住。真模型時第一版不一定會寫出這種話，demo 用 mock 錄最穩。

### 2026-12-04 整合授信報告 Agent 變更（F-35～F-61 → 實際 F-50～F-76）

- 變更文件：[docs/changes/README變更_20261204_授信報告Agent.md](docs/changes/README變更_20261204_授信報告Agent.md)。整合進 README 第 0～8 節（平台改名「行員 AI 工作台」、背景、功能表、技術選擇、鐵律 13～16、測試、里程碑 M5、明確不做、待決定）與新的第 13 節「流程 A：授信報告 Agent」。
- 編號順延（對照在計畫第 0 節）：功能 +15（F-30～F-49 保留給 AWS）、測試 +11、鐵律 +1、變更文件的「新第 11 節」放第 13 節；變更文件引用流程 B 的舊編號換成實際編號。
- 計畫：[docs/plan-credit-memo.md](docs/plan-credit-memo.md)（資料規格、引擎介面、報告段落、分工）。沒有收到研究紀錄檔，`docs/research/` 不用建。

### 2026-12-04 F-31 文件判讀（對帳單圖片 → 核對卡）

- 新工具 `extract_document`（需要確認）：上傳的 png／jpg／pdf 經 LLM 閘道看圖（Bedrock Converse 的 image／document block；anthropic provider 原格式就支援；mock 依 sha256 或檔名回 `statement_wang.json`），抽出文件種類、機構、日期與每筆持有部位（含信心高／低），抽出文字再過 Guardrails INPUT。
- 核對卡：表格可直接改，模型看不清楚（null）或低信心的數字格標黃；按「確認寫入」才以改過的值寫進這個 session 的 `external_holdings`，取消不寫；之後 `get_client_profile` 會帶出他行部位。
- 示範對帳單 `data/demo/statement_wang.png`（虛構，`scripts/make_demo_docs.py` 產生）：照 README 12.5 改成跟王建民一致（RR5 單一國家基金 400 萬約佔一半）、浮水印「模擬資料」，第 2 筆市值故意模糊；腳本名照 README（先用過的 `make_demo_statement.py` 只存在一個 commit，直接改名）；Pillow 加進 `requirements-dev.txt`；mock 劇本：上傳 → 判讀 → 核對卡 → 確認後列出寫入的部位。
- 測試 208 passed（新增 T-HN-031 對帳單這一半、T-HN-032 五個；不 import boto3 的子行程測試也跑對帳單）；docker＋headless Chrome 上傳 png、改模糊那格、確認寫入，實測正常。
- 判斷：他行部位只存在這次 session（不寫回 `data/wealth/`），跟「理專確認過的面談資料」同一層級；美元部位不換匯，台幣合計只加台幣（沒有匯率資料，避免算錯）。

### 2026-12-04 AWS 前端與 Guardrails 第二層（F-32～F-35）

- F-34 (a)：合規檢查在規則之後，建議書文字再過 Guardrails（OUTPUT）；被擋算 BLOCK（`GR-OUTPUT`），跟規則共用「退回 → 修正 → 重檢」；AWS 失敗時標 error，不默默通過。
- F-35：頂端服務狀態列（模型＋4 個 AWS 服務的燈、重新檢查）；步驟面板每步標服務（`Transcribe・示範`、`規則檢查`、`Guardrails`…）。
- F-32／F-33：對話框 📎 上傳；音檔 → Agent 呼叫 `transcribe_meeting` → `summarize_meeting`；右側「面談紀錄」分頁：播放、重點附時間（點了跳播）、KYC 落差提示、客戶負面情緒段落、逐字稿。mock 劇本接上（王建民：「想衝高一點報酬」→ 提醒重做 KYC，不改 KYC）。
- 測試 202 passed（新增 T-HN-031 Agent 端到端、T-HN-034 合規第二層）；docker＋headless Chrome 上傳 wav 實測正常。

### 2026-12-04 合併 W4（AWS 後端）＋F-29

- W4：`backend/app/cloud/`（S3、Transcribe、Guardrails、Comprehend 的 aws／mock 兩版、狀態檢查、錯誤分類）、上傳與狀態 API（`api_cloud.py`）、面談工具 `transcribe_meeting`／`summarize_meeting`、`scripts/aws_setup.py`／`aws_check.py`、`docs/aws-setup.md`、T-HN-030～038。合併時只有 ARCHITECTURE 衝突（兩邊各自加列，都保留）。檢查過：只建私有 bucket（封鎖公開存取、加密、1 天刪除）與 Guardrail，沒有公開資源、沒有個資。
- W4 的判斷（記錄）：Guardrails aws 失敗時退回同一份離線規則（policy.json 禁止用語等）並標 fallback、狀態燈變紅，不用 fixture；mock Guardrails 不把單獨的「保本」當違規（那是 R-W13 依方案判斷）；上傳中繼資料只在記憶體。
- F-29：`wealth/montecarlo.py`（歷史月報酬重抽樣、固定種子、1,000 次）＋`plan_goal(method=monte_carlo)`；新工具 `get_proposal`；建議書加「客戶版摘要」「理專面談重點」兩段（同樣經過禁用語與數字檢查）；mock 劇本：蒙地卡羅、客戶不想碰海外（只投資台灣重新配置並重檢）、客戶版摘要；前端「列印客戶版」（高齡大字）。
- 整合時修掉：`build_allocation` 工具把引擎的商品明細（名稱、RR、費用）蓋成精簡版，改成沿用引擎結果；揭露段遇到 `deposit` 假商品會錯。
- 測試 200 passed（含 T-HN-030～038 與 F-29 的 6 個）。

### 2026-12-04 F-28 主管覆核與匯出 PDF（P1）

- 上方「身分」切換理專／主管；主管頁：待覆核清單、建議書唯讀、合規檢查、核准／退回（退回必填意見）、稽核紀錄。
- 退回後建議書解鎖，理專看到意見，Agent 的提示詞也帶著意見；可修改重檢後再送出。
- 稽核紀錄 `backend/app/wealth/audit.py`：只增不改，記憶體＋`data/runtime/audit.jsonl`（不進 git）；送出、核准、退回、理專改段落都會記。
- 匯出 PDF：瀏覽器列印，A4，`@page` 每頁頁首（客戶、文件編號、狀態）、頁尾警語與頁碼；沒加 PDF 套件。
- T-HN-029（5 個測試）；全部 161 passed。docker＋headless Chrome 實測：送出 → 主管退回（空白意見被擋）→ 理專看到退回意見；PDF 3 頁、頁首頁尾正常。
- 時間一律用台灣時間（UTC+8）：容器沒有時區資料，原本顯示 UTC。

### 2026-12-03 整合財管建議書 Agent 變更（F-19～F-29，對應變更文件的 F-10～F-34）

- 變更文件：[docs/changes/README變更_20261203_財管建議書Agent.md](docs/changes/README變更_20261203_財管建議書Agent.md)。整合進 README 第 0～8 節與新的第 11 節；計畫：[docs/plan-wealth-proposal.md](docs/plan-wealth-proposal.md)（含編號對照、資料規格、引擎介面、合規輸入輸出格式）。
- 編號依使用者指示改成 F-19～F-29、T-HN-016～029（對照表在計畫第 0 節）；資料檢索已整合，所以變更文件第 9 點照做：知識庫內容換成財管文件，沿用 F-10～F-15 的程式。
- 已完成：
  - F-19 流程切換：`backend/app/workflows/`（`retail_demo` 5 個工具、`wealth_proposal` 11 個工具，各自的提示詞與範例問題）；session 帶 `workflow_id`，Agent 迴圈只給該流程的工具；`GET /api/workflows`。
  - F-20 財管假資料（W1）：`scripts/generate_wealth_data.py`、`data/wealth/`、T-HN-017。
  - F-10／F-11 內容（W2）：知識庫換成 35 份財管文件（內規 5、商品說明書 24、警語範本、法規摘要 4、FAQ），251 段；黃金集 30 題 recall@5 100%、找不到題 3/3；引用 ID 改為 `KB-POL-02-03` 格式；找不到門檻 0.4 → 0.5（校準見 `kb/search.py` 註解）。
  - 財管工具 10 個（`get_client_profile`…`submit_for_review`），建議書狀態 `wealth/proposal.py`（存在 session）、`wealth/workbench.py`；工具結果的 `_events` 由迴圈轉成 `proposal_updated`、`compliance_result` 串流事件。
  - API：`/api/wealth/clients`、`/api/wealth/clients/{id}`、`/api/wealth/products`、`/api/proposals/{id}`、`PATCH /api/proposals/{id}/sections/{section_id}`（理專改段落後自動重跑合規檢查）。
  - F-26 前端理專工作台：流程切換、客戶清單（KYC 狀態、高齡標記）、右側「步驟／建議書／合規檢查」分頁、段落編輯、合規檢查輪次與規則依據連到知識庫。
  - F-27 mock 劇本（`llm/providers/mock_wealth.py`）：王建民（第一版故意 BLOCK → 修正 → WARN 說明）、陳怡君（KYC 過期停止）、林美華（教育金）。
- 知識庫問答（T-HN-012、014）改在流程 B 測（流程 R 不再有 `search_bank_docs`）。
- W3 引擎合併後整合時修掉：建議書事件與工具結果互相參照（JSON 無法序列化，改深拷貝）；流程 B 一輪約 25 次工具呼叫，`Workflow.max_steps` 設 40；Dockerfile 漏帶 `data/wealth`。
- 測試：T-HN-016～028 全部有測試，`bash scripts/run_checks.sh` 156 passed、黃金集 recall@5 100%。部署到伺服器，T-HN-007 通過。

### 2026-12-03 整合 AWS 服務整合變更（F-30～F-40）

- 變更文件：[docs/changes/README變更_20261203_AWS服務整合.md](docs/changes/README變更_20261203_AWS服務整合.md)（另一個對話寫的）。整合進 README 第 2、3、4（鐵律 12）、5（T-HN-030～038）、8 節與新的第 12 節。
- 分工依使用者指示：AWS 那份只管「哪一站用哪個 AWS 服務、怎麼呼叫」；建議書流程與第一層合規規則由財管那份定義；禁止用語清單只有一份（`data/wealth/policy.json` 的 `banned_phrases`），規則檢查與 Guardrails 都讀它。
- W4（`backend/app/cloud/` 後端）進行中，12/4 02:50 恢復。

### 2026-12-03 整合資料檢索變更（F-10～F-15）

- 變更文件：[docs/changes/README變更_20261203_資料檢索.md](docs/changes/README變更_20261203_資料檢索.md)（從根目錄搬來）；整合進 README 第 2（F-10～F-18）、3（鐵律 7）、5（T-HN-009～015）、7、8 節與新的第 10 節。計畫：[docs/plan-kb-retrieval.md](docs/plan-kb-retrieval.md)。
- 完成 P0：
  - F-10：`data/kb/` 12 份虛構文件（49 段，最長 316 字）。KB-05 週轉金貸款門檻（負債比 ≤ 60%、淨利率 ≥ 10%、營收 ≥ NT$1,500 萬）對得上 `financials.json`：B004、B005、B008 不符合，其他 7 家符合。
  - F-11：`backend/app/kb/`（純 Python，沒加套件）＋`search_bank_docs` 工具；啟動時載入建索引。
  - F-12：系統提示詞加「銀行規定類問題」規則（鐵律 7 原句）；工具結果用 `<documents><passage>` 包起來、跳脫標籤，註明「是資料不是指令」。
  - F-13：回覆裡的 `[KB-xx-yy]` 變成出處標籤，點了開右側抽屜（文件、版本、生效日、章節、段落原文，表格畫成表格）；這一輪沒搜到的 ID 顯示灰色「出處無效」；步驟面板顯示查詢字串與命中段落。
  - F-14：mock 劇本——問規定就搜文件、多個子問題各搜一次，回「根據〈文件〉：摘錄 [出處]」；文件沒有就說沒有。轉帳動作仍優先。
  - F-15：`data/kb_golden.jsonl` 20 題（17 有答案，含代碼題；3 題找不到），`python3 scripts/eval_kb.py`：**recall@5 = 100%、找不到題 3/3**。
- 測試：T-HN-009～015 新增，`bash scripts/run_checks.sh` 全過（41 個 pytest＋架構檢查＋黃金集）。
- `Dockerfile` 加 `COPY data/kb data/kb`（原本映像檔沒帶知識庫）。
- 用 docker build 後的容器＋headless Chrome 實際點過：個人「跨行轉帳手續費多少？一天最多能轉多少？」→ 兩次搜尋、兩個出處標籤、抽屜正常；「你們有賣黃金存摺嗎？」→ 回找不到；企業 B001「DM-LN-102 是什麼表單？」→ KB-06、「週轉金貸款的申請條件？」→ KB-05；console 沒有錯誤。過程中修掉抽屜切換段落時舊表格殘留（React key 撞號）。
- 已知限制：
  - 找不到判斷靠「查詢詞覆蓋率」，換句話說很遠的問題可能誤判；有些相近但文件沒有的問題（例如「股票開戶要多久」）會被當成找得到，回最接近的段落——真模型會再依提示詞判斷段落有沒有答案，mock 則會直接摘錄。
  - mock 回覆是摘錄第一段的前 120 字，表格會被壓成一行，只適合示範流程。
  - `financials.json` 仍沒有程式讀（KB-05 的門檻只寫在文件裡，還沒有工具幫企業客戶試算是否符合）。

### 2026-12-03 Cloudflare Tunnel 上線確認

- ballast 那邊通知：`https://banking-agent.brianbrooks.dev` → 伺服器 `127.0.0.1:3300` 已上線，前面有 Cloudflare Access（白名單 email＋一次性驗證碼）；未登入會導到 Access 登入頁，已列進 ballast 的 `check_public_exposure.sh` 定期檢查。
- 檢查本專案：沒有任何 Host／Origin 檢查（沒有 TrustedHostMiddleware、CORS 設定；前端用相對路徑 `/api` 同源呼叫），**不需要加允許來源，也不用重建**。
- 在伺服器模擬 cloudflared 的 header（`Host: banking-agent.brianbrooks.dev`、`X-Forwarded-Proto: https`、`X-Forwarded-For`、`Cf-Connecting-Ip`、`Origin`）實測：`GET /` 200、`/api/health` 正常、建 session＋一輪對話完成。仍只綁 `127.0.0.1:3300`。

### 2026-12-03 依 repo-docs-workflow skill 檢查文件

- 拿 skill 的 README／PROGRESS／ARCHITECTURE／CLAUDE.md 規格逐項比對，補上缺口（只改文件與檢查程式的註解，沒改程式行為）：
  - README 第 4 節末的 ARCHITECTURE 更新規則：改成條列，補上「資料表／欄位／索引／migration／資料檔格式」與「每次整合完變更文件要從頭檢查 ARCHITECTURE」。
  - CLAUDE.md 規則 1：補變更文件檔名格式、整合後要檢查 ARCHITECTURE。
  - ARCHITECTURE：基準 commit 更新為 `ca2aad0`；加樹狀總覽；「資料與儲存」明寫沒有資料庫／索引／快取／備份，並加「誰讀、誰寫」表（發現 `financials.json` 目前沒有任何程式讀取、`loans.json` 只有 API 回傳但前端沒顯示）；部署寫明沒有 compose profile；測試一節寫明沒有 CI、沒有評測資料。
  - `scripts/check_architecture.py`：同步成 skill 版（只差三行註解，行為相同）。

### 2026-12-03 初始化：四份文件、骨架、伺服器部署

- 依 [docs/初始化指令_20261203_華南黑客松_huanan-agent.md](docs/初始化指令_20261203_華南黑客松_huanan-agent.md) 建立專案；專案名改為 `banking-agent-hackathon`（指令檔原文保留，未改內文）。
- 計畫：[docs/plan-skeleton.md](docs/plan-skeleton.md)。
- 文件：README、PROGRESS、ARCHITECTURE、CLAUDE.md、`scripts/check_architecture.py`（照指令原文）。
- 完成 F-01～F-07（P0），並完成 F-08（重置、示範客戶切換）、F-09（`docs/submission/` 三份空白範本）。
  - 後端：FastAPI、LLM 閘道（bedrock／anthropic／mock）、手動 Agent 迴圈、工具註冊表＋5 個工具（查餘額、查交易、支出統計、查約定收款人、轉帳〔需確認〕）、記憶體 BankStore。
  - 假資料：種子 20261203，個人 20、企業 10、帳戶 42、交易 5238 筆（2026-06-01～11-30）、貸款 9、財報 20。
  - 前端：左對話、右步驟面板、確認卡、示範客戶下拉、重置。
  - 用 headless Chrome（Playwright）實際點過：分析支出 → 轉帳確認卡 → 確認 → 餘額更新，畫面正常。過程中修掉一個白畫面 bug（useEffect 回傳了 `scrollIntoView()` 的回傳值）。
- 測試：`bash scripts/run_checks.sh` 全部通過（T-HN-001～006、008）。
- 筆電：`docker compose up --build` 可開 `http://localhost:3300`，mock 模式。
- GitHub：`https://github.com/brianlin142/banking-agent-hackathon`（公開）。
- 伺服器部署（commit `0d1cd76`）：`bash scripts/deploy_remote.sh` → clone 到 `~/banking-agent-hackathon`、build、啟動，健康檢查通過。部署前確認 3300 沒被佔用，**沿用 3300，不用改 Cloudflare 路由**。伺服器沒有 `.env` → mock 模式。
- T-HN-007（伺服器上 `bash scripts/check_server_isolation.sh`）**通過**：3000 → 307、3100 → 307、3200 → 200（與部署前相同）；ballast 6 個容器、radar 1 個容器照常執行；本專案只綁 `127.0.0.1:3300`。伺服器上打一輪 mock 對話正常。
- 對外網址 `https://banking-agent.brianbrooks.dev` 回 302 導向 Cloudflare Access 登入頁（路由與 Access 生效；登入後的畫面需人工確認）。
- 部署腳本小修：健康檢查等待時不再印出「連線被重設」的雜訊；修完再部署一次，確認腳本可重複執行。

## 整合時的判斷

| 日期 | 衝突或模糊之處 | 決定 | 原因 |
|---|---|---|---|
| 2026-12-03 | 指令裡的專案名 `huanan-agent`、網址 `huanan.brianbrooks.dev` | 全部改為 `banking-agent-hackathon`（repo、compose 專案、伺服器 `~/banking-agent-hackathon`）、`banking-agent.brianbrooks.dev`（Access policy `banking-agent-team`）；指令檔與檔名保留原文 | 使用者補充指示 |
| 2026-12-03 | 技術表寫「LLM 預設 bedrock」，但 `.env.example` 只能放欄位名稱、F-01 要乾淨筆電能直接跑 | `LLM_PROVIDER` 沒填時當作 `mock`；正式 demo 在 `.env` 填 `bedrock` | 沒有憑證時 bedrock 一定失敗；demo 穩定優先 |
| 2026-12-03 | F-03 只要求 3 個示範工具，但 F-06 確認卡需要一個「會動到錢」的工具才能 demo | 多做 `list_payees`、`transfer_funds`（需確認）共 5 個工具 | 讓確認卡與 T-HN-003 有實際對象 |
| 2026-12-03 | ARCHITECTURE 開頭要寫「對應的 commit」，但同一個 commit 無法寫進自己的 hash | 開頭寫「基準 commit」＝本次修改之前的 HEAD；第一個 commit 寫「無」。要查實際對應的 commit：`git log -1 -- ARCHITECTURE.md` | 技術上不可能自我引用 |
| 2026-12-03 | Anthropic 備用模型未指定 | 預設 `claude-opus-5-5`、effort `low`（回得快）、啟用 server-side fallback（拒答時自動換備援模型） | 目前最新的 Opus；demo 重視速度 |
| 2026-12-03 | 指令說 Bedrock 用 boto3 Converse；Anthropic SDK 另有 Bedrock 用的 client | 照指令用 boto3 `bedrock-runtime` Converse | Workshop 帳號一定有 bedrock-runtime；不綁定 Claude 以外的模型 |
| 2026-12-03 | 資料檢索 F-11 寫「最高分低於門檻回 not_found」，但 BM25 分數的大小跟查詢長度、文件長度有關，用黃金集試過找不到一個能分開「有答案」與「沒答案」的分數門檻 | 改用「查詢詞（去掉虛詞後）被前幾段涵蓋的 idf 加權比例」≥ 0.4，或有代碼精確命中，才算找到；常數 `NOT_FOUND_COVERAGE` 在 `backend/app/kb/search.py` 開頭 | 黃金集 17 題有答案的最低 0.486、3 題沒答案最高 0.366，門檻放中間 |
| 2026-12-03 | 10.5 說 mock 的 `query` 用原問題 | 原問題含多個子問題（用 ？。； 切）時，每個子問題各搜一次 | demo 題「手續費多少？一天最多能轉多少？」用原問題只會搜到 KB-01，第二個問題沒有出處 |
| 2026-12-03 | 10.5 的 mock 關鍵字清單 | 照清單，另外加「約定、年費、貸款、信貸、房貸、開戶、營業時間、客服、補發、黃金、保管箱、個人資料」 | 黃金集與 demo 題會用到；「黃金、保管箱」是為了讓找不到題也走文件檢索，回「文件中沒有」而不是去查餘額 |
| 2026-12-03 | 「轉帳手續費」與「轉帳」劇本衝突 | 有「轉／匯＋金額」或「轉給／匯給」才算轉帳動作；否則有規定類關鍵字就查文件 | 照 10.5「轉帳劇本優先」但不讓「轉帳手續費」被當成轉帳 |
| 2026-12-03 | 工具結果要包成 `<documents>` 給模型，但工具 handler 回傳的是 dict（前端步驟面板也要用） | `Tool` 加選填欄位 `render_for_model`；Agent 迴圈有它就用它產生給模型的文字，前端仍拿 dict | 不改既有工具、不改既有欄位（規則 4 只新增） |
| 2026-12-03 | 10.3 說「依標題結構切段」，沒說表格與文字的關係 | 同一標題下的文字與表格放得下（500 字）就合併成一段；表格太長才依列切、每段重複表頭 | 表格脫離說明文字會看不懂；12 份文件都放得下 |
| 2026-12-03 | KB-05 的財務門檻要對得上 `financials.json`，但財報沒有流動資產欄位（流動比率算不出來） | 門檻用負債比、淨利率、營收 | 只用財報有的欄位 |
| 2026-12-03 | 中文斷詞用二字組，「信貸」「定存」「一天最多」等口語詞會跟文件用字對不上 | 在文件內文補同義說法（例如「個人信用貸款（俗稱信貸）」「定期存款（定存）」「每日上限就是一天最多可以轉出的金額」），不做同義詞表 | 最簡單、可見、不用改程式；同義詞表留給 F-16 向量召回解決 |
| 2026-12-03 | README 說檢索「啟動時載入」，但文件格式錯會讓服務起不來 | 啟動時載入；失敗只印警告，服務照常起來（搜尋時才回錯誤）。T-HN-009 會在 commit 前擋掉格式錯誤 | demo 穩定優先 |
| 2026-12-03 | 伺服器 `.env` 由人手動放 | compose 的 `env_file` 設 `required: false`，沒有 `.env` 也能啟動（mock） | 部署不必等 `.env`；之後放好 `.env` 再跑一次 `deploy.sh` 即可 |
| 2026-12-03 | 財管變更文件用 F-10～F-34、T-HN-009～027，與已整合的資料檢索、AWS 變更撞號 | 依使用者指示：財管 F-19～F-29、T-HN-016～029；AWS F-30～F-40、T-HN-030～038；P2（原 F-32～34）不編號；對照表在計畫第 0 節 | 規則 4：已用的編號不改 |
| 2026-12-03 | 兩份變更文件都要新增章節、AWS 那份自稱「鐵律 8」 | 財管放 README 第 11 節、AWS 第 12 節（第 10 節是資料檢索）；AWS 的鐵律改為 12 | 第 8～11 條已被財管那份用掉 |
| 2026-12-03 | AWS 變更要求另寫 `docs/plan-aws-services.md` | 先併進 `docs/plan-wealth-proposal.md`（W4 一節） | 時間緊，一份共用規格讓四條線對齊 |
| 2026-12-03 | 「推介」是否包含建議方案裡保留（keep）的既有部位 | 包含：R-W02／03／04／06 檢查方案裡所有項目；R-W07（新推介 RR5）只看 new | 依 KB-POL-03「保留的 RR5 也算推介」；王建民劇本才會在第一版被擋 |
| 2026-12-03 | R-W08 閉鎖期與期限比較 | `max(閉鎖月數, 到期月數) > 投資期限×12` 才 WARN | 結構型商品到期前不能自由贖回，兩者都算 |
| 2026-12-03 | R-W14 數字追溯的範圍 | 只檢查 Agent 寫的段落（理專手改的段落、程式產生的封面／揭露不檢查） | 理專手改是人的責任；程式段落數字本來就來自資料 |
| 2026-12-03 | 流程 R 原本有知識庫問答，題目改成財管 | 知識庫換成財管文件；`search_bank_docs` 只放在流程 B，流程 R 保留轉帳等 5 個工具 | 零售規定文件已移除，留著工具只會一直回「找不到」 |
| 2026-12-03 | 知識庫引用 ID 改成 `KB-POL-02-03`，注入測試文件 `KB-99` 不符合新格式 | 改名 `KB-TEST-99`（舊檔刪除，W2 處理） | 新正規表示式 `KB-[A-Z]+-[A-Z]*\d{2,3}-\d{2}` |
| 2026-12-04 | F-29 沒有專屬測試 ID（T-HN-029 是主管覆核） | 蒙地卡羅併入 T-HN-019（目標試算）、後續對話併入 T-HN-024（王建民 mock 端到端） | 不新增編號；性質相同 |
| 2026-12-04 | W3 把「單一市場 ≤ 60%」實作成「單一資產類別 ≤ 60%」，沒有市場（地區）集中度規則 | 照程式；「只投資台灣」方案不會被擋，mock 回覆提醒市場集中 | 程式為準（CLAUDE.md 規則 2） |
| 2026-12-04 | 授信變更文件的編號 F-35～F-61、T-HN-028～046、鐵律 12～15 跟既有編號重複 | 一律順延：F +15（F-50～F-76）、T-HN +11（T-HN-039～057）、鐵律 +1（13～16）；README 第 13 節 | CLAUDE.md 第 4 條：已用的編號不改名；F-30～F-49 已保留給 AWS |
| 2026-12-04 | 變更文件建議把 B 的報告骨架與規則執行器抽成共用模組 `reports/`、`rules/` | 不抽；A 自己實作 `backend/app/credit/`，直接重用 B 的純函式（數字追溯 `wealth/numbers.py`、稽核 `wealth/audit.py`）、合規結果格式相同；報告放 `session.proposal`，前端面板共用 | 變更文件允許「抽不乾淨就讓 A 自己實作」；B 的 `Proposal`／規則跟財管欄位綁很緊，交件前抽會動到 B 已通過的測試 |
| 2026-12-04 | 變更文件 M5 寫「B 的 P1 與 A 的 P0 誰先做【待確認】」 | 不用問：B 的 P1（F-28、F-29）已完成 | 現況 |
| 2026-12-04 | 第三份 F-258：伺服器「登入已過期」的原因 | 從 repo 查：`compose.yaml` 沒有 volume，`data/runtime/` 跟著容器走；伺服器 `.env` 沒填 `AUTH_SECRET` 時，每次 `deploy.sh`（`up --build`）重建容器就產生新的 `auth_secret`，所有舊 token 簽章對不上 → 401 → 前端顯示「登入已過期」。修正：`deploy.sh` 自動補 `AUTH_SECRET`＋期限拉長；`data/runtime/` 掛 volume 仍待決定 | 推論，沒有登入伺服器實測（子代理不 ssh） |
| 2026-12-04 | 第三份 4.6：選「個人」後又問分流題 | 原因兩個：(1) 官網開場的分流題是前端靜態文字，不在後端對話紀錄裡，mock 劇本看不到「上一題」，把「個人」當成新需求又問一次分流題；(2) 後端 `ask_choice` 會先用 `text_delta` 串流題目、`choices` 事件也帶 `question`，前端兩個都畫，同一題出現兩次。修正：mock 把分流選項文字本身當作回答；前端題目已經串流出來就不再畫；後端 `Conversation.asked` 同一題第二次回錯誤給模型 | 程式檢查同一題只出現一次（T-HN-201） |
| 2026-12-04 | 第三份第 1 點編號總表：小幫手實作用的 T-HN-161～170、程式註解混用鐵律 32／33／34 | 測試改 T-HN-191～200（161→191…170→200）；註解「只推薦目錄／只讀 data/public」→ 鐵律 36、「遮罩／log 不記原文」→ 鐵律 37；T-HN-199 題數上限測試改成每題文字不同（同一題會被 T-HN-201 擋） | 總表為準 |
| 2026-12-04 | 今天幾份變更文件各自取號、撞號（鐵律 32～35、T-HN-144～170） | 一律照 UI／UX 第三份第 1 點的總表：UIUX 一 F-240～249／鐵律 32／T-HN-140～149；UIUX 二 F-250～254／T-HN-180～184；UIUX 三 F-255～259、F-320／T-HN-185～189、201、202；引導式工作頁 F-280～319／鐵律 34～35／T-HN-155～163；小幫手 F-260～279／鐵律 36、37／T-HN-190～200。鐵律 33 空號 | 總表為準；README 已照這張寫。**已被第四份總表取代**（見本表最後幾列） |
| 2026-12-04 | 小幫手測試編號改過三次 | 變更文件 T-HN-144～154 → 第二份改 160～170（實作時用 161～170）→ 總表定為 **190～200**（144→190…154→200）；程式現在是 191～200（190 是 Playwright 首頁三張卡，沒自動化） | 144～149 跟 UIUX 一撞、160～163 跟引導式撞 |
| 2026-12-04 | 引導式工作頁測試編號 | 變更文件寫 T-HN-155 起；plan-uiux 一度改成 190 起、行銷與客服子代理用過 210～214、220～224；最後照總表回到 **155～163**（每個模組各一組，檔名區分），210 起讓給 AWS、230 起給企業端收件 | 總表為準 |
| 2026-12-04 | 鐵律對照 | 小幫手變更文件 32、33 → 第二份改 33、34 → 總表 **36、37**；引導式變更文件 34、35 → plan 一度順延成 35、36 → 總表 **34、35**；**AWS 變更文件寫 37，但 37 已是小幫手（程式註解已用），順延成 38** | 已用的編號不改（CLAUDE.md 第 4 條）。待辦：`backend/app/guided/*`、`frontend/src/guided/*` 等註解仍寫「鐵律 35（變更文件寫 34）／36（寫 35）」，應改成 34／35；`docs/plan-aws-live.md` 的鐵律 37 應為 38（程式與計畫本次沒改）。**已被第四份總表取代**：AWS 回到 37、小幫手改 33、36 |
| 2026-12-04 | 企業端收件沒有功能編號 | 取新區段 F-330～F-339（用到 F-336），README 標「交接」；測試沿用實作的 T-HN-230～236 | F-320 起保留給零星 UI 修正 |
| 2026-12-04 | 組員企業端指引也有 F-40～F-42（數字點回出處、進度軸、工作頁步驟） | 那是組員指引自己的編號，跟 README 第 2 節 AWS 的 F-40～F-47 不同；README 不收組員指引的 F 編號 | 避免混淆 |
| 2026-12-04 | 引導式工作頁的 AI 文字 | 目前一律是固定劇本，經 `backend/app/guided/texts.py` 取用、不經模型（不論 `LLM_PROVIDER`）；README 第 23 節開頭寫明 | demo 穩定；AWS 變更文件也列為「明確不做」 |
| 2026-12-04 | F-254 行員姓名拿掉「（虛構）」的範圍 | 除了 `data/auth/demo_accounts.json`、`data/credit/cases.json`、`scripts/generate_credit_data.py`，**也改了組員的 `data/partner/credit/cases.json`**（RM 姓名） | 首頁、報告、企業端顯示的經辦人姓名一致 |
| 2026-12-04 | 伺服器 `AUTH_SECRET` | 已固定（`deploy.sh` 沒填時補一組、不輸出值）；**固定後大家要重新登入一次**，之後部署不再被登出 | 第三份 F-258 |
| 2026-12-04 | CR-001「修正後只剩 WARN」但變更文件沒指定是哪條 WARN | 讓 CR-001 的負責人近 12 個月有 1 次延遲繳款（已結清）→ R-C10 WARN；額度 350 萬對上限約 320 萬是 109%，不觸發 R-C08 | 劇本要有「BLOCK → 修正 → 只剩 WARN → 寫說明」，跟流程 B 一致 |
| 2026-12-04 | UI／UX 第四份第 1 點的編號總表（取代第二、三份） | 小幫手鐵律 36 → **33**（只導覽、不辦事）、37 → **36**（先遮罩再處理）；AWS 鐵律 38 → **37**；README 鐵律 38 改成空號。小幫手測試 T-HN-190～200、引導式鐵律 34～35／T-HN-155～163、AWS T-HN-210～215 不變；UIUX 四 F-321～F-324／T-HN-203～207。改過的地方：README 第 0 節摘要、F-262、F-269、F-273（原本誤寫「T-HN-190～154」）、T-HN-163（「T-HN-001～154」改成「T-HN-001～149、T-HN-190～200」）、第 4 節鐵律 33～38 與新增總表、第 7、8 節、12.9、22 節開頭、22.3、22.3.4；ARCHITECTURE `backend/app/guide/`（33～34 → 33、36）、`backend/app/guided/`（35～36 → 34～35）、`docs/changes/` 三列；`docs/plan-aws-live.md`（38 → 37）、`plan-uiux.md`、`plan-guide-agent.md`、`plan-guided-staff.md`（加註最後編號） | 第四份第 1 點：以總表為準。小幫手程式註解已由改程式的子代理改成 33、36；引導式少數註解還是舊號（見「程式待辦」） |
| 2026-12-04 | AWS 第二份內文寫「鐵律 38」 | 照 UI／UX 第四份總表寫 **37** | 兩份同一天，總表明確說 AWS 是 37 |
| 2026-12-04 | AWS 第二份的實機代號 vs. 實際回報 | 照變更文件：實機 A＝`aws_check.py` 環境檢查；後台流程 B 王建民、流程 A CR-001 是**實機 E** 第 3 點（Bedrock 主線），不是實機 A | 變更文件第 4.1、4.3 節 |
| 2026-12-04 | 實機 D 流程 B 第 2 次沒觸發 `GR-OUTPUT` | 照實記「沒觸發」，不改劇本也不改驗收：Opus 第一版本來就沒寫「一定會回本」；Guardrails 的攔截能力由直接呼叫 `apply_guardrail` 的拒絕主題測試證明；mock 劇本照樣會觸發（demo 用 mock 錄這段可展示） | 變更文件 4.5 第 5 點預期會被標，但那句是 mock 劇本故意加的 |
| 2026-12-04 | 流程 B 122 秒、流程 A 182 秒 | 記「通過，慢不算失敗」，照常記耗時、影片剪掉等待；不改成 mock 錄 | AWS 第二份第 3 節改掉了「超過 90 秒就用 mock」 |
| 2026-12-04 | Opus 5.5 跑 CR-001 的建議額度是 NT$3,000,000，mock 劇本（與 demo 腳本旁白）是 350 萬 | 不改劇本；README 12.9.4 與 demo 腳本註明用 Bedrock 錄時旁白照畫面數字講 | 真模型自己決定額度；數字仍由程式試算、規則檢查通過 |
| 2026-12-04 | 實機 C 的錄音檔：README 第 8 節舊的預設是「音檔也 commit」 | 照 AWS 第二份改成**待決定、決定前不 commit**；ARCHITECTURE 暫存表列一行 `data/demo/meeting_wang.m4a`（目前不存在） | 第二份第 4.7 節 |
| 2026-12-04 | UI／UX 第四份的 README 位置寫「21.10～21.12（21.7 導覽列改寫）」 | 21.7 保留（官網 72px 照舊），加註後台由 21.10 取代；21.10＝導覽列再調整（F-321、F-322）、21.11＝清單收合（F-323）、21.12＝白畫面（F-324）；第四份寫的「引導式工作頁 5.1」是 README 23.1.1 | 第四份只改後台 `frontend/`，官網導覽列不動 |
| 2026-12-04 | F-325 編號 | 文件沒用過；程式註解（`web/src/other/GuideChat.tsx`、`other.css`）已用 F-325 指同一件事，就用 F-325；之後從 F-326、T-HN-216 起（第四份原本寫「F-325 起」） | 不改已在用的編號 |
| 2026-12-04 | 組員個人端帳本與健檢測試用 T-HN-203～207，與 UI／UX 第四份撞號 | 組員的改成 T-HN-221～225；README「之後從 T-HN-216 起」改成 226 起 | 第四份已合進主線在用，不改已在用的編號；組員分支尚未合併 |
| 2026-12-04 | UI／UX 第五份的 F-325（客服品質共通精簡）跟第四份的小幫手開場撞號 | 改成 **F-356** | F-325 已在 README、程式註解（`web/src/other/`）使用；CLAUDE.md 第 4 條 |
| 2026-12-04 | UI／UX 第五份的 F-330～F-336（投研報告七項）跟「交接：企業端送件進後台」撞號 | 改成 **F-370～F-376**（330→370…336→376），另開 F-370～F-379 給第五份投研 | 主代理給的指示寫「F-326～F-355 照舊」，但 F-330～F-336 已在 README 20.7、PROGRESS 使用；F-357 主代理剛用在官網錯誤邊界、F-358 起已宣告給零星修正，用 F-358～F-364 會跟之後的零星修正撞，所以另開一段 |
| 2026-12-04 | UI／UX 第五份的 T-HN-216～225（客服、投研） | 改成 **T-HN-243～252**（216→243…225→252） | 216～220 組員個人信貸、221～225 個人帳本與健檢（見「合併組員 feat/personal-loan-web」） |
| 2026-12-04 | UI／UX 第五份的 T-HN-230～236（重置 Demo、行銷五項、下一步不卡住）跟企業端收件交接撞號 | 改成 **T-HN-253～259**（230→253…236→259）；T-HN-226～229、237～242 照舊；之後從 **T-HN-260** 起（主代理原本說 T-HN-253 起） | `backend/tests/test_intake.py` 已用 T-HN-230～236；主代理給的指示寫「T-HN-226～242 照舊」沒注意到這段 |
| 2026-12-04 | UI／UX 第五份第 0 點：「合併了原本的第五～九份，已整合過舊版的以本份為準」 | repo 裡沒有第五～九份的舊版（`docs/changes/` 只有第一～四份），沒有差別要記 | — |
| 2026-12-04 | UI／UX 第五份第 0 點第 3 條：第 4.2 節（不顯示示範／模擬／虛構）沒有指定 README 位置；21.13～21.20 剛好是 4.4～4.9 的八段 | 4.1、4.2 都放進 21.0（「留什麼、刪什麼」與「不顯示示範／模擬／虛構」兩段）；4.3 放鐵律 35 補充、21.0 只放指向；21.13 客服、21.14 投研、21.15 收件（細節在 20.8）、21.16 行銷、21.17 法遵、21.18 財管授信、21.19 首頁、21.20 知識庫 | 照文件第 0 點第 3 條的整合位置，沒指定的就近放 |
| 2026-12-04 | 文件說功能表「接在 F-324 後面」 | 接在 F-325、F-357 之後另起一張表（零星修正表後面、交接表前面） | F-325 已存在；照主代理指示 |
| 2026-12-04 | 鐵律 34 寫「規則代碼可以出現，但放在收合的『依據』裡」，第五份拿掉「依據」、規則代碼不上畫面 | 鐵律 34 不改原文，加一行第五份註記 | 鐵律不改號、不刪；第五份第 2 節改掉的是顯示方式 |
| 2026-12-04 | 鐵律 9「有 BLOCK 時不能送出覆核」與第五份「下一步不卡住」 | 不衝突：財管的 BLOCK 關卡留在最後送出那一步（鐵律 35 補充的關卡表），中間步驟才放行 | 第五份 4.3 |
| 2026-12-04 | UI／UX 第七份用 T-HN-247～250 | 改成 **T-HN-260～263**（247→260 盤點檔、248→261 必要揭露、249→262 全頁掃描、250→263 功能不變）；之後從 **T-HN-264** 起（文件原寫 T-HN-251 起） | T-HN-247～252 已被第五份（投研）改號使用；CLAUDE.md 第 4 條。程式註解（`web/src/lib/displayText.ts`）已照新號寫 T-HN-262 |
| 2026-12-04 | UI／UX 第七份的 F-360～F-364、「接在 F-359 後面」 | F-360～F-364 照用（查過 repo 沒人用）；功能表接在第五份表後面；**F-358～F-359 保留給第六份**（官網企業貸款）；之後從 **F-365** 起（README 原寫「之後從 F-358 起」的三處都改了） | repo 裡沒有第六份的文件，F-358、F-359 目前空著；第七份說第六份用到 F-359，所以先保留。**第六份之後整合時要再對照**：第五份已把 F-356 改號給客服，第六份若用到 F-356 或其他已用號要另外改 |
| 2026-12-04 | 第七份第 2 節：「第五份待決定『官網要不要也做示範／虛構過濾』」 | 改成**已決定：官網也做**（README 第 8 節劃掉、21.0 加「官網也適用」、改掉的既有規定表加一列） | Brian：前台跟後台都要 |
| 2026-12-04 | 第七份第 0 點第 3 條：第 4 節判斷規則放「21.0 的補充」、文件裡的「第 4 節」「第 4.2 節」「第 5 節 T-HN-249」等內部引用 | 放在 21.0「不顯示示範／模擬／虛構」之後，標題「21.0 第七份判斷規則」；README 裡的引用改成指向「第 21.0 節第七份判斷規則」與新的 T-HN 號；第 1 節的頁面範圍與第 3.1 節順序放進第 2 節第七份表的說明 | 文件第 1、3.1 節沒有指定 README 位置，就近放在功能表 |
| 2026-12-04 | 第七份第 0 點第 7 條「附上第 3.2 節的刪除清單」 | PROGRESS 只放「每頁刪了什麼、刪幾條留幾條」的摘要表（骨架，各代理填）；逐條清單在 `docs/ui-text-inventory.md` | F-363 本身就說 PROGRESS 放摘要；逐條清單太長 |

## 待辦

### 【待確認】（需要決定）

1. ~~題目~~：已定為「理專 AI 工作台：財管建議書 Agent」（12/3）。
2. **組員 GitHub 帳號與 email**：給我帳號就能加成 collaborator。
3. ~~**Bedrock 模型 ID 與 region**~~：已定（12/4 AWS 第二份）us-west-2、`us.anthropic.claude-opus-5-5`，筆電 `.env` 已填。
4. **伺服器版 LLM**：目前伺服器沒有 `.env` → mock。要用 anthropic 就在伺服器 `~/banking-agent-hackathon/.env` 放 `LLM_PROVIDER=anthropic` 與金鑰後跑 `bash scripts/deploy.sh`。
5. **repo 公開**：已照預設設為公開（T-HN-006 通過，資料全虛構）；若要改私人請告知。
6. `LLM_PROVIDER` 沒填 = mock、Anthropic 預設 `claude-opus-5-5`／effort `low`：見上表，可討論。
7. **資料檢索的工程預設**（README 10.3 表）：文件 12 份、段落上限 500 字／重疊 50、BM25 k1=1.5 b=0.75、召回 BM25 20／代碼 10、取前 5 段、找不到門檻＝覆蓋率 0.4、黃金集 20 題、recall 門檻 90%。目前都照預設，要改請告知。
8. **F-16 向量召回的 Bedrock embedding 模型 ID**：沒有就只用兩路（目前狀態），不影響 demo。
9. **財管的工程預設數字**（README 11.5、計畫第 2 節）：高齡 65 歲、單一商品 ≤ 30%、單一市場 ≤ 60%、預備金 6 個月、KYC 365 天、修改上限 3 輪、找不到門檻 0.5。目前都照預設。
10. **Demo 錄影**：是否需要事先錄一份 mock 流程影片當備援。

### 人工事項

- Kiro 2000 credits：**12/3 23:59 前兌換**。
- 12/4 早上前：筆電先 `docker compose build`，確保映像檔與套件都已下載（現場網路不穩也能跑）。

### 程式待辦

- ~~用真的 Bedrock 跑一輪~~：12/4 已用 Opus 5.5 跑過冒煙測試、企業端、流程 B、流程 A（AWS 實機串接第二份）；剩實機 B、D、F、G 與小幫手 F-45。
- 企業貸款問「擔保品是什麼？」用 Opus 5.5 回「查不到」並提供預約回電、沒有給定義（待改進；今天不改 prompt）。
- 程式註解的鐵律編號照第四份總表改：`backend/app/guide/*`、`web/src/other/GuideChat.tsx`、`backend/tests/test_guide.py` 已由改程式的子代理改成 33、36（尚未 commit）；還沒改的：`backend/tests/test_guided_engine.py`、`docs/guided-module-howto.md` 寫「鐵律 35」指畫面不顯示程式碼的，應為 34；`backend/app/credit/guided.py` 兩處寫「鐵律 34」指不呼叫模型／步驟由人推進的，應為 35。
- 資料檢索 P1：F-16 向量召回還沒接上檢索；P2 的 F-18 不做。
- 題目確定後：結合「客戶資料工具＋文件檢索」的 demo 題（例如企業客戶問「我符不符合週轉金貸款資格」→ 讀財報＋查 KB-05）。

## 2026-12-04 企業客戶模組（Chris 範圍）

- 14:10 模組掛勾：步驟清單抽成共用 `backend/app/partner/steps.py`（使用者決定，企業貸款行為不變）；模組對照表 `partner/modules/handlers.py`（`api.py` 的畫面資料、對話、事件、預約回電與 Agent 迴圈依 `state["module"]` 查表）；registry 尾端登記 `biz-account`、`trade-lc`、`payroll`（`planned`，尚不分派）；`OTHER` 移除「開戶」。計畫見 `docs/plans/README_企業客戶模組計畫.md`。
- 14:30 企業開戶 `biz-account` 上線（active）：六個步驟從空白開始、一次一題（指引 3.7 問句）、中途問答不改步驟與已填值、實質受益人 25% 判斷、應備文件依組織型態／實質受益人／辦理人產生、預約臨櫃面簽（需確認＋稽核）、F-41 五站、開戶申請書簡表；F-40「代表人」「持股比例」等連回您填寫的資料。測試 `test_biz_account.py` 22 個。
- 共用檔的附加：`panels.py` 白名單加 `ba_form`、`ubo_table`、`booking`；`handlers.py` 加一行；`agent/loop.py` 系統提示加上模組的 `PROMPT`；`llm/providers/mock_partner.py` 看到【企業開戶模組】轉給模組自己的劇本；`api.py` 表單與文件說明依代碼分派（`BA-APP`、`BA01`～）；前端 `Panels.tsx` 登記三個元件，最後一步按鈕改由模組指定（企業貸款仍是「送出申請」）。
- 待協調：多個模組上線後首頁開場改中性問句與模組選項（會改到企業貸款開場）。
- 14:45 薪資轉帳 `payroll` 上線（active）：六個步驟從空白開始、問句照指引 3.6、示範名單 12 筆抓出 3 筆錯誤並可行內修正、員工開戶安排（人數一行＋方式）、約定書（確認需確認＋稽核）、示範媒體檔（固定 80 位元組、檔尾筆數與金額核對、下載 `GET /api/partner/payroll/media`）、F-41 五站；員工身分證與帳號在畫面與 API 一律遮罩。「發薪」與企業貸款的衝突由 `payroll/dispatch.py` 判斷。測試 `test_payroll.py` 18 個。
- 整合時的判斷：示範名單第 9、11 列帳號重複時兩列都標待確認，所以「其餘」是 8 列（指引例子寫 9 列）；撥薪帳號由客戶自己在對話輸入時，對話紀錄保留原文；尚未在本行開戶時擋在第 1 步並請客戶先辦理企業開戶（自動串接到企業開戶是 P1）。
- 15:00 進口開狀 `trade-lc` 上線（active）：六個步驟從空白開始、問句照指引 2.6、輸入規定示範對照、UCP 600 一致性（提示期間不足或裝運日晚於效期會擋「下一步」）、依貿易條件預勾單據（CIF 加保險單 110%）、保證金與手續費試算（示範匯率，萬元）、印 SWIFT 代號的開發信用狀申請書、F-41 五站。測試 `test_trade_lc.py` 22 個。
- 待協調：隊友新加的「問 AI 小幫手」浮動按鈕會蓋住工作頁右下角的「檢視表單」「下一步」（已寫進計畫 README 第 8 節）。
- 待協調：企業開戶第 1 步的「個資同意」先用自己的 `ba_form` 內一行文字＋按鈕暫代，個人理財的 `consent` 元件做好後可換。
- 15:55 企業端分兩層（使用者要求，版型同個人端）：`#/business` 改成四張服務卡片（`web/src/pages/BusinessPage.tsx`），點了進 `#/business/<模組 id>`；企業開戶／薪資轉帳／進口開狀由前端代客戶送出第一句話（`web/src/business/services.ts`，走既有分派），企業貸款直接顯示原開場；正在辦別的業務時先確認「開啟新對話」；進行中的模組卡片標「填寫中」（`/api/partner/customer` 附加 `module_id`）。進到非企業貸款模組時，對話從客戶第一句話開始顯示（首頁的企業貸款開場不顯示，企業貸款程式未改）。官網首頁企業卡片說明改成四項業務。
- 16:20 方案說明憑證圖（`PRD-SME-01～06`）改成國內銀行「企業貸款產品說明書」格式（使用者要求）：檔頭文件編號／版次／生效日；一～十條列（適用對象、資金用途、申請資格、額度、期限含寬限期、還款方式、利率含計息方式、擔保條件含信保、相關費用含開辦費／提前清償／遲延違約金、應備文件）；注意事項、借款人簽章欄、客服與申訴管道。條款文字放 `products.json` 新欄位 `sheet_common` 與各方案 `sheet`（既有欄位與引用欄位名稱不變）；可點的數字框改成只框數字本身。
- 16:40 授信申請書（D01）改成企業戶授信申請書格式（使用者要求）：一、申請人基本資料（加實收資本額、主要股東、營業概況）；二、申請授信內容（授信種類、動用方式、利率依本行核定並附方案利率區間、還款方式改讀案件資料）；三、保證及擔保（連帶保證人與關係、擔保品、信保成數）；四、最近三年財務概況表；五、申請人聲明事項（聯徵查詢、個資告知、利害關係人、不代表同意授信）；簽章加連帶保證人；「以下由本行填寫」收件日期／經辦／覆核／主管（只有空白欄，沒有准駁）。前端 `Sheet` 加 `notes` 區塊與 `office` 欄。另：憑證圖網址帶檔案修改時間（`?v=`）、圖片回應 `no-cache`，重新產生圖後瀏覽器不會沿用舊圖、框跟圖對不上。
- 16:55 demo 的 401 錯誤期別標示加強（使用者要求）：第一次上傳的是 2026 年 5–8 月（非最近兩期），Agent 在對話明確指出「已上傳／應為」並請重新上傳，重新上傳正確後回「期別正確」；應備文件該列改黃底＋左粗框、舊檔名劃掉、一行「期別不符：已上傳…；應為最近兩期…」、重新上傳按鈕閃動提示。清單項目加 `got`／`need`（`partner/engine/documents.py`）。
- 17:00 文件狀態改成圖示（使用者要求）：已備妥＝綠色打勾、待補＝白色空心圓、需更新＝紅色叉叉（`ui.tsx` 的 `Status`，文字留在 aria-label／title；文件說明視窗圖示旁附文字）；期別不符那一列改成淡紅底＋紅色左框，與紅叉一致。
