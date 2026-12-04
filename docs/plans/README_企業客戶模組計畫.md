# 企業客戶模組：預計要做的事（2026-12-04 13:53）

給隊友與 Chris：這份是接下來要做的事與已定案的決定。規格以下列文件為準，本檔只整理順序與分工。

- 規格：`docs/指引_20261204_企業開戶與企業主理財.md`（企業開戶）、`docs/指引_20261204_進出口開狀與薪轉代發.md`（進口開狀、薪資轉帳）、主指引 0.1 節（核心精神）
- 變更文件：`docs/changes/變更_20261204_企業開戶與企業主理財.md`、`docs/changes/變更_20261204_進出口開狀與薪轉代發.md`
- 16:30 凍結功能；17:30 交件。

## 0. 13:50 合併後的路徑對照（指引寫的是合併前的路徑）

brianlin142 13:50 把行員後台與官網合併進本 repo，企業端程式被搬到下列位置。指引裡的路徑一律照這張表換算。

| 指引寫的 | 現在的位置 |
|---|---|
| `backend/app/modules/<模組>/`、`modules/registry.py` | `backend/app/partner/modules/<模組>/`、`backend/app/partner/modules/registry.py` |
| `main.py` 的 `/api/customer/*` | `backend/app/partner/api.py` 的 `/api/partner/*` |
| `app/steps.py`（共用步驟清單） | `backend/app/partner/steps.py` |
| `frontend/src/modules/<模組>/`、`components/Panels.tsx` | `web/src/business/modules/<模組>/`、`web/src/business/components/Panels.tsx` |
| `data/<模組>/` | `data/partner/<模組>/` |
| `http://localhost:3400/#/customer` | `http://localhost:3300/#/business`（官網；舊網址會轉址） |

- 新增檔案要登記進 `ARCHITECTURE.md`，commit 前跑 `python scripts/check_architecture.py`。
- 合併後的全部測試基準（13:58）：629 通過、2 失敗。其中架構文件那項已補登記修好；客服品質的 `test_T_HN_125_mock_batch_end_to_end`（session 404）是合併前就有的，不屬本範圍。

## 1. 範圍與已定案的決定

| 項目 | 決定 |
|---|---|
| 這條工作線負責 | Chris 的範圍：**企業開戶 `biz-account`**、**進口開狀 `trade-lc`**、**薪資轉帳 `payroll`** |
| 不做 | 企業主理財 `owner-wealth`（Chris 13:45 取消）；個人理財 `personal-wealth`（歸隊友） |
| 共用的步驟清單程式 | **抽成共用**（使用者 13:52 決定）：目前寫在 `modules/sme_loan/flow.py`，移到 `app/steps.py`，企業貸款改成呼叫它、行為不變。這一項例外地會改到企業貸款與共用檔，其他共用檔仍照範圍邊界「只附加」 |
| 先做哪個 | **企業開戶**，再薪資轉帳、進口開狀 |
| 回歸基準 | 全部測試（見第 0 節）；企業端是 `test_partner_*.py`；每個 commit 前都要跑 |

## 2. 第一個 commit：模組掛勾（單獨推，推完請隊友拉）

1. `app/steps.py`：共用步驟清單（狀態 done／需重新確認／未開始、可否開啟、目前步驟、下一步、回上一步、步驟畫面資料）。每個模組只提供自己的步驟內容：`inputs(step)`、`can_next(step)`、`summary(step)`、元件資料、下一步的總結句。
2. `modules/sme_loan/flow.py` 改呼叫 `app/steps.py`，對外函式名稱不變。
3. 模組對照表 `HANDLERS = {"sme-loan": ...}`：`main.py` 的對話、事件、畫面資料，以及 `agent/loop.py` 的工具，都依 `state["module"]` 查表。之後每個模組只加一行。
4. `modules/registry.py` 尾端加 `biz-account`、`trade-lc`、`payroll` 三筆（先標 `planned`，不會被分派到）；`OTHER` 移除「開戶」。
5. 模組狀態放 `state["m"][模組 id]`（用 `setdefault`），不改 `state.initial()` 既有欄位、不改 `VERSION`。

## 3. 企業開戶（P0）

步驟：公司基本資料 → 實質受益人辨識 → 開戶目的與往來 → 應備文件 → 帳戶與服務設定 → 預約臨櫃面簽 →（F-41）

| # | 內容 |
|---|---|
| 1 | `data/biz-account/`：`policy.json`（UBO 門檻 25、內部計分、文件規則、F-41 時間、禁用詞）、`documents.json`（BA01～BA10）、`kb/KB-BA-01` 第三、四條 |
| 2 | `modules/biz_account/engine.py`＋測試：`identify_ubo`（持股超過 25%；25.0 不算、25.1 算；無人超過改高階管理人員；豁免）、`document_checklist`（公司／獨資合夥、代理人多授權書與代理人身分證明、內部高風險多資金來源說明）、`aml_risk`（只供內部，不回傳前端） |
| 3 | 工具與 mock：從空白開始，一次只問一題（指引 3.7 問句逐字），回答即時填進工作頁；中途發問直接回答、不改步驟與已填值 |
| 4 | 工作頁：步驟 1、2、3、4、6（第 5 步 P0 只有帳戶種類與企業網銀兩欄）；新元件 `ubo_table`、`booking`（登記到白名單） |
| 5 | F-40：「代表人」「持股比例」可點，連回「您填寫的資料」；F-41：預約受理 → 資料預審 → 臨櫃面簽與身分核驗（前三站在動） |
| 6 | 開戶申請書（預填）簡表，內容全部來自前面各步 |

**底線**：第 1、2、4、6 步可從空白走完；「持股比例」可點；企業貸款測試全過。

## 4. 薪資轉帳（P0，企業開戶之後）

步驟：撥薪帳戶與條件 → 員工名單 → 名單檢核 → 員工開戶安排 → 約定書與權限 → 首次撥薪檔。P0 做第 1、2、3、5、6 步：示範名單 12 筆含 3 筆錯誤，檢核身分證檢查碼、帳號重複與金額；產生固定長度的示範媒體檔（檔頭／明細／檔尾）；身分證與帳號遮罩；新元件 `roster_table`；和企業貸款「發薪」關鍵字的衝突用 `modules/payroll/dispatch.py` 判斷（句中沒有「借、貸、融資、缺」才進薪轉）。

## 5. 進口開狀（P0，時間允許）

步驟：交易基本資料 → 輸入規定檢核 → 信用狀條件 → 應提示單據 → 額度與保證金 → 申請書確認。引擎做 UCP 600 一致性規則（第 6、14、28、30、31 條）、SWIFT code 格式、保證金試算；`lc_check` 是 P1，P0 用 `health_lights`。

## 6. 三個模組共通

- 主指引 0.1：Agent 對客戶一無所知、沒有預設資料；開啟新對話後欄位全空；不讀 `data/credit/` 與其他模組的狀態。
- 第一句話不明確時只問一題澄清（各模組 `intent.py`）；中途問答每模組 mock 至少 8 題。
- 文字依主指引 7.1；客戶端不出現「洗錢」「制裁」「可疑」「風險等級」「高風險」「一定可以」。
- 每 30～45 分鐘 commit＋推私有 repo；推之前先跑測試。

## 7. 待協調（需要隊友知道）

- 步驟清單抽成共用（第 2 節）會改到 `modules/sme_loan/flow.py`，行為與測試不變。
- 多個模組上線後，首頁開場要改成中性的問句，並提供模組選項（目前是企業貸款的資金用途問題）。這會改到企業貸款的開場，上線前先和隊友確認。
- `booking` 元件由企業開戶先做，個人理財可以共用。

## 8. 給隊友：14:25 demo 發現的共用介面問題（還沒改，請負責的人處理）

在 `http://localhost:3310/#/business` 走完企業開戶時發現，四項都不是企業開戶模組本身的程式。

| # | 問題 | 怎麼重現 | 相關檔案 | 建議改法 |
|---|---|---|---|---|
| 1 | 表單視窗的「列印表單／關閉」按鈕被官網頁首蓋住，點不到；企業貸款的授信申請書等表單也一樣 | 任一步驟按「檢視表單」，右上角按鈕在頁首底下 | `web/src/business/ui.tsx`（`FormModal`、`.formbar`）、`web/src/business/business.css`、官網外框 `web/src/site/` | 讓 `.formbar` 疊在頁首之上（z-index），或把它移到視窗內 |
| 2 | 一進企業端，首頁開場是企業貸款的問句「請問本次申請資金的主要用途為何？」與用途選項；客戶說要開戶後才出現開戶的開場 | 打開 `#/business` | `backend/app/partner/modules/sme_loan/service.py` 的 `greet()`（首頁開場由企業貸款模組產生） | 多個模組上線後改成中性問句（例：「請問本次欲辦理的業務為何？」）＋各模組選項按鈕；會改到企業貸款開場，請負責企業貸款的人決定 |
| 3 | 對話框的提示字固定是「擔保品是什麼？」，在企業開戶等其他模組不對題 | 進入企業開戶流程後看左下輸入框 | `web/src/business/pages/Customer.tsx`（`Composer placeholder`） | 改成由後端依目前模組提供（例：開戶時「實質受益人是什麼？」），或不顯示 |
| 4 | 應備文件的檔名是連結，但沒有憑證圖的文件（企業開戶的 BA01～）點了會打開空的憑證檢視器 | 企業開戶第 4 步上傳任一文件後點檔名 | `web/src/business/components/Panels.tsx` 的 `ChecklistView` | 只有 `i.source` 有內容時才把檔名做成連結 |
| 5 | 隊友新加的「問 AI 小幫手」浮動按鈕蓋住工作頁右下角的「檢視表單」「下一步」等按鈕 | 任一模組走到需要捲到底的步驟 | 官網外框的浮動按鈕（`web/src/site/` 或 `web/src/business/`） | 工作頁底部留白，或把浮動按鈕移到對話欄 |
