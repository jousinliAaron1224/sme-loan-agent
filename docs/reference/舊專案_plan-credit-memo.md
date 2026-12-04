# 計畫：授信報告 Agent（流程 A）

來源：[docs/changes/README變更_20261204_授信報告Agent.md](changes/README變更_20261204_授信報告Agent.md)，已整合進 README 第 0～8 節與第 13 節。交件 2026-12-04 17:30，**取捨時以 demo 穩定為優先**。

這份計畫同時是**平行開發的共用規格**：資料欄位、函式介面、ID 一律照這份；要改先改這份。

## 0. 編號對照

既有編號都在用（F-30～F-49 保留給 AWS、T-HN-030～038 是 AWS、鐵律 12 是 AWS），所以變更文件的編號一律順延：

| 變更文件 | 實際 | 規則 |
|---|---|---|
| F-35～F-61 | **F-50～F-76** | +15（F-49 之前保留給 AWS） |
| T-HN-028～046 | **T-HN-039～057** | +11 |
| 鐵律 12～15 | **鐵律 13～16** | +1 |
| 新的 README 第 11 節（11.1～11.8） | **README 第 13 節（13.1～13.8）** | 11 是流程 B、12 是 AWS |
| 變更文件第 9.x、10、11 節 | 13.5.x、13.6、13.7 | |
| R-C01～R-C15、X-01～X-07、KB-CR-*、KB-IND-*、KB-REG-05～07 | 照用 | 沒有衝突 |

變更文件裡引用流程 B 的舊編號（它寫的是 B 變更文件的原編號）換成實際編號：F-10 流程架構 → **F-19**；F-12／F-13 知識庫與檢索 → **F-10／F-11**；「9.3 數字追溯」→ **11.5.3**；F-20 建議書模型 → **F-24**；F-22 送出關卡 → **F-25**；F-26 稽核紀錄、F-27 列印 → **F-28**；「T-HN-009～027 照樣通過」→ **既有 T-HN-001～038 全部照樣通過**；T-HN-025 合規不經模型 → **T-HN-027**。

| 實際 | 內容 | 優先 |
|---|---|---|
| F-50 | 流程 `credit_memo` 與案件清單 | P0 |
| F-51 | 授信假資料 `data/credit/` | P0 |
| F-52 | 授信知識庫文件（16 份） | P0 |
| F-53～F-62 | 工具：案件、借戶、文件齊備、財務分析、往來實績、三流交叉驗證、外部資料、額度試算、擔保信保、5P 評等、合規檢查 | P0 |
| F-63 | 授信報告與撰寫 | P0 |
| F-64 | AI 審查員 | P0 |
| F-65 | 授信條件建議 | P0 |
| F-66 | 送審（需確認） | P0 |
| F-67 | 畫面 | P0 |
| F-68 | mock 劇本 | P0 |
| F-69 | 自動化測試 | P0 |
| F-70～F-74 | 審查部畫面、補件通知草稿、貸後預警、匯出、同業比較 | P1 |
| F-75、F-76 | 財報 PDF、外部資料 API | P2（不做） |

| 測試 | 內容 | | 測試 | 內容 |
|---|---|---|---|---|
| T-HN-039 | 流程 A 註冊與切換 | | T-HN-049 | 送審關卡 |
| T-HN-040 | 授信假資料可重現且一致 | | T-HN-050 | 疑點不得隱藏 |
| T-HN-041 | 財務比率 | | T-HN-051 | 不做授信決定 |
| T-HN-042 | 營運週轉金與額度 | | T-HN-052 | 個資遮罩 |
| T-HN-043 | 三流交叉驗證 | | T-HN-053 | mock 端到端 CR-001 |
| T-HN-044 | 文件齊備 | | T-HN-054 | mock 端到端 CR-002 |
| T-HN-045 | 授信合規規則逐條 | | T-HN-055 | mock 端到端 CR-003 |
| T-HN-046 | 同一人／同一關係人限額 | | T-HN-056 | 合規檢查不經模型 |
| T-HN-047 | 5P 評等 | | T-HN-057 | 審查部決定（P1） |
| T-HN-048 | 審查員唯讀 | | | |

## 1. 判斷（記進 PROGRESS「整合時的判斷」）

- **共用模組不抽**：變更文件建議把 B 的報告骨架與規則執行器抽成 `backend/app/reports/`、`backend/app/rules/`。B 的 `Proposal`、`check_compliance` 跟財管欄位綁得很緊，現在抽會動到 B 已通過的 38 個測試，交件前風險太高。改成 A 自己實作 `backend/app/credit/`，**直接重用** B 的純函式：數字追溯 `wealth/numbers.py`（`collect_facts`、`untraced_numbers`）、稽核 `wealth/audit.py`；合規結果的格式跟 B 相同（前端 `CompliancePanel` 共用）。
- **報告放在 `session.proposal`**：A 的 `CreditReport` 跟 B 的 `Proposal` 放同一個欄位（「這個流程的文件」），兩者都有 `sections`、`fact_values`、`citations`、`compliance_history`、`public()`；所以 Agent 迴圈的 `proposal_updated`／`compliance_result` 事件、`write_section` 的段落檢查、前端建議書面板都可以共用。`write_section` 依文件種類（`kind`）分派禁用語清單與段落 ID。
- **`write_section` 共用一個工具名**（變更文件寫「沿用 B 的 write_section」）；A 的段落 ID 是 `c1_summary`…（第 4 節）。
- 流程 B 的 P1 已做完，所以 A 的 P0 直接開始（變更文件 M5 的【待確認】不用問）。
- 平台名稱「理專 AI 工作台」→「行員 AI 工作台」只改畫面標題與 README，程式 ID 不改。

## 2. 分工（平行）

| 工作 | 誰 | 檔案（只動這些） |
|---|---|---|
| C1 授信資料與計算引擎：F-51、F-53～F-62、F-64 的規則式審查員、F-65 的試算 | 子代理 C1 | `scripts/generate_credit_data.py`、`data/credit/*`、`backend/app/credit/*`（不含 `report.py`、`workbench.py`）、`backend/tests/test_credit_data.py`、`test_credit_engine.py`、`test_credit_compliance.py`（T-HN-040～047、050～052 的引擎部分、056） |
| C2 授信知識庫：F-52 | 子代理 C2 | `data/kb/KB-CR-*`、`KB-IND-*`、`KB-REG-05～07`、`data/kb_golden.jsonl`（加授信題）、既有 KB 測試裡寫死的文件數 |
| 報告模型、工具、流程、AI 審查員（模型版）、mock 劇本、API、前端、端到端測試、文件 | 主對話 | 其他全部 |

子代理規則：在自己的 worktree 分支 commit；**不改** README／PROGRESS／ARCHITECTURE／CLAUDE.md；`check_architecture`（T-HN-008）在分支上失敗是預期的；回報時列出新增／修改的每個檔案與一句用途。測試用主 repo 的 venv：在 worktree 的 `backend/` 下跑 `/Users/brianlin/Desktop/banking-agent-hackathon/backend/.venv/bin/python -m pytest -q`。不能動到既有 `data/seed/`（T-HN-004 比對）。

## 3. 資料規格（`data/credit/`，C1 產生）

共通：JSON、UTF-8、`indent=1`；金額新台幣整數元；`as_of` = `2026-11-30`；陣列檔是 `{"note": "虛構示範資料，模擬資料", "as_of": "2026-11-30", "items": [...]}`；種子 `20261204`。身分證字號一律 `FAKE-ID-` 開頭、統編沿用 `customers.json` 的 `FAKE-TAX-Bxxx`。借戶是既有企業客戶 B001～B010；名稱、負責人、產業、員工數沿用 `data/seed/customers.json`。

### 3.1 `cases.json`
`case_id`（CR-001…CR-010）、`customer_id`、`rm_id`（`RM01`）、`rm_name`（「陳經理（虛構）」）、`requested_amount`、`facility_type`（`working_capital`／`capex`／`term_loan`）、`purpose_code`（`inventory_purchase`、`payroll_and_operations`、`equipment`、`refinance_disclosed`；禁止用途 `stock_investment`、`real_estate_speculation`、`relending`、`undisclosed_refinance` 只出現在測試）、`purpose_text`、`tenor_months`、`repayment`（文字，例如「按月付息、到期還本」）、`secured`（布林）、`collateral_ids[]`、`guarantors[]`（`{name, relation, id_no}`）、`sme_guarantee_requested`（布林）、`documents_received[]`（文件代碼，3.10）、`applied_on`、`status`（`draft`）。

### 3.2 `borrowers.json`
`customer_id`、`name`、`tax_id`、`history`（一句沿革）、`founded_year`、`capital`、`employees`、`industry_code`（`furniture`、`agri_wholesale`、`food_service`、`logistics`、`food_mfg`、`metal_mfg`、`design`、`medical`、`renovation`、`hospitality`）、`industry_label`、`industry_doc`（`KB-IND-01`～`05` 或 null）、`sme_category`（`manufacturing`／`other`）、`responsible_person`（`{name, id_no, title}`）、`shareholders[]`（`{name, pct}`）、`related_companies[]`（`{name, tax_id, relation, credit_balance}`）、`same_related_parties[]`（`{name, relation, credit_balance}`）、`bank_interested_party`（`null` 或 `{relation, note}`）、`is_sme`。

### 3.3 `financials_3y.json`
每筆 `{customer_id, year, source, revenue, cogs, opex, depreciation, interest_expense, net_income, cash, receivables, inventory, other_current_assets, fixed_assets, total_assets, payables, short_term_debt, other_current_liabilities, long_term_debt, equity}`，2023～2025。2024、2025 的 `revenue`、`net_income` **等於** `data/seed/financials.json`。`total_assets = 流動資產 + fixed_assets`、`total_assets = 負債 + equity`（產生器保證平衡）。

### 3.4 `vat_401.json`
每筆 `{customer_id, year, bimonth (1～6), period: "2025-01/02", sales, purchases}`，2024-01/02～2026-09/10。

### 3.5 `account_monthly.json`
每筆 `{customer_id, month: "YYYY-MM", inflow, outflow, end_balance, avg_daily_balance}`，2024-01～2026-11。**2026-06～11** 的 `inflow`＝該客戶帳戶正數交易加總、`outflow`＝負數交易絕對值加總、`end_balance`＝當月最後一筆 `balance_after`（從 `transactions.json` 算）。

### 3.6 `jcic_mock.json`
`{customer_id, other_bank_loans: [{bank: "他行甲（虛構）", type, balance, short_term (布林)}], overdue_12m, bounced_checks_12m, rejected_account (布林), inquiries_3m, responsible_person: {overdue_12m, bounced_checks_12m, note}, simulated: true}`。

### 3.7 `external_mock.json`
`{customer_id, registry_changes: [{date, item}], lawsuits: [{date, type, amount, status}], penalties: [{date, agency, kind: "勞動"|"環保", amount}], news: [{date, title, tone: "negative"|"neutral"|"positive"}], simulated: true}`。

### 3.8 `collateral.json`
`{collateral_id, customer_id, type: "不動產"|"定存單"|"機器設備", appraised_value, lien_rank, owner, description}`。

### 3.9 `policy_credit.json`（物件）
README 13.5.2 的欄位，加上：`version`、`as_of`、`documents`（3.10）、`crossval`（13.5.3 門檻：`x01_diff: 0.10`、`x02_gap: 0.20`、`x03_ratio: 0.5`、`x04_gap: 0.20`、`x04_dso_days: 30`、`x05_margin_change: 0.08`、`x06_dio_days: 45`、`x07_drop: 0.40`）、`forbidden_purposes`、`sme_criteria`（`manufacturing: {capital_max: 80000000, employees_max: 200}`、`other: {revenue_max: 100000000, employees_max: 100}`）、`score_weights`（`people .2, purpose .15, payment .3, protection .2, perspective .15`）、`rating_table`（總分下限 → 評等 1～10）、`industries`（`industry_code → {label, outlook_score}`）、`approval_tiers`（`[{max_amount, secured, max_rating, level}]`，level 是 `分行經理`／`區域授信中心`／`總行授信審議委員會`）、`rate_bands_by_rating`（`"1": [2.2, 2.6]`…）、`interested_party_board_threshold`（工程預設 10,000,000）、`banned_phrases`（「已核准」「同意貸放」「保證還款」「無風險」「一定核貸」…）、`ai_disclaimer`（「本授信報告由 AI 輔助產生，經 RM 審閱；內容為建議，不代表核貸決定」）、`max_revision_rounds: 3`、`review_questions: {min: 3, max: 8}`。

### 3.10 文件代碼（`policy_credit.documents`，依據 KB-CR-03）
`D01 授信申請書`、`D02 公司登記資料`、`D03 負責人身分證明`、`D04 最近三年財務報表`、`D05 最近兩期 401 營業稅申報書`、`D06 擔保品權狀與估價報告（擔保授信）`、`D07 同一關係人資料表`、`D08 會計師查核報告（總授信 ≥ 3,000 萬）`、`D09 信保送保申請書（申請信保）`、`D10 保證人資料（有保證人）`。每筆 `{code, name, when: "always"|"secured"|"audited_threshold"|"sme_guarantee"|"guarantor", basis: "KB-CR-03"}`。

### 3.11 腳本化案件的設計值（產生器要讓算出來的值落在附近）

| 案件 | 設計值 |
|---|---|
| CR-001 匠心木作家具行（B010），週轉金 5,000,000、12 個月、信用＋信保、文件齊全 | 2025 營收 61,339,290（seed，比 2024 +13%）；2025 年 401 銷項合計約 53,000,000（X-01 差約 14%，high）；本行 2025 入帳比 2024 約 −12%（X-02，high）；應收帳款成長遠高於營收、DSO 增加（X-04，medium）；營運週轉金建議上限約 3,200,000（申請 5,000,000 → 156% → R-C08 BLOCK；改 3,500,000 → 109% 不觸發）；信保 8 成；負責人近 12 個月有 1 次延遲繳款已結清 → R-C10 WARN（所以修正後「只剩 WARN」）；其他規則都過 |
| CR-002 綠野有機農產行（B006），週轉金 8,000,000、**無擔保** | 負責人是本行某分行職員的二親等血親 → `bank_interested_party` 有值 → R-C04 BLOCK；有一筆定存單擔保品 `CL-B006-TD`（估值約 9,500,000，放款值 ≥ 8,000,000）在 `collateral.json` 但案件一開始沒用；改成擔保後 R-C05 WARN（金額 ≥ 1,000 萬門檻不觸發董事會、但利率條件 WARN 一律出現）；週轉金上限 ≥ 8,000,000/1.2，所以 R-C08 不觸發；沒有 high 疑點 |
| CR-003 青田咖啡（B002），週轉金 3,000,000 | `documents_received` 缺 `D05`、`D07` → 停在文件齊備 |
| 其他 7 件 | B001、B003、B004、B005、B007、B008、B009 各一件，隨機（固定種子），金額 1～15 百萬 |

## 4. 引擎介面（`backend/app/credit/`，C1 實作；主對話的工具照這裡呼叫）

所有函式回傳可 JSON 化的 dict；金額整數、比率 4 位小數、天數 1 位小數。`case_override` 是 dict，覆蓋案件欄位（RM 在對話中改成擔保、改金額時用）。

- `store.py`：`CreditError(Exception)`；`CreditStore`（屬性 `policy`、`as_of`；方法 `cases()`、`case(case_id)`、`borrower(customer_id)`、`customer(customer_id)`（seed）、`financials(cid)`（年度升冪）、`vat(cid)`、`monthly(cid)`、`jcic(cid)`、`external(cid)`、`collaterals(ids)`、`customer_collaterals(cid)`、`bank_loans(cid)`（seed `loans.json`））；`get_credit_store()`（快取；資料夾 `CREDIT_DATA_DIR`，預設 `<repo>/data/credit`；seed 用 `DATA_DIR`）。找不到丟 `CreditError`。
- `masking.py`：`mask_ids(text: str) -> str`（`FAKE-ID-ABC123` → `FAKE-ID-****23`，統編同理，保留最後 2 碼）、`mask_obj(obj)`（遞迴）、`UNMASKED_RE`。
- `documents.py`：`required_documents(case, policy, total_credit)`、`check_documents(store, case_id, case_override=None) -> {case_id, required: [{code, name, reason, basis}], received, missing: [...], complete}`。
- `external.py`：`get_external_checks(store, case_id) -> {jcic, registry_changes, lawsuits, penalties, news, warnings: [str], stop: bool, stop_reason, simulated: true}`（拒絕往來 → stop）。
- `financials.py`：`ratios(fy: dict, prev: dict | None = None) -> dict`（`current_ratio`、`quick_ratio`、`debt_ratio`、`interest_coverage`、`revenue_growth`、`gross_margin`、`net_margin`、`dso`、`dio`、`dpo`、`cycle_days`、`working_capital`）；`analyze_financials(store, case_id) -> {years: [{year, source, ...ratios}], flags: [{metric, year, value, threshold, message}]}`。公式：流動資產＝cash＋receivables＋inventory＋other_current_assets；流動負債＝payables＋short_term_debt＋other_current_liabilities；速動＝(cash＋receivables)／流動負債；負債比＝(流動負債＋long_term_debt)／total_assets；EBIT＝revenue－cogs－opex－depreciation；利息保障＝EBIT／interest_expense（利息 0 → null）；DSO＝receivables／revenue×365；DIO＝inventory／cogs×365；DPO＝payables／cogs×365；營運週轉天數＝DSO＋DIO－DPO。
- `relationship.py`：`analyze_bank_relationship(store, case_id) -> {months: [...最近 12 個月], inflow_2024, inflow_2025, inflow_growth_2025, avg_inflow_12m, avg_daily_balance_3m, avg_daily_balance_prev_9m, balance_drop_months, loans: [{loan_id, type, outstanding, status}], bank_short_term_debt}`。
- `crossval.py`：`run_checks(fin_years, vat, monthly, policy) -> {checks: [7 筆，含 triggered], findings: [只有觸發的], high_count, medium_count, low_count}`；`cross_validate(store, case_id)` 包裝。每筆 `{finding_id: "X-01", severity, title, period, a: {label, value}, b: {label, value}, diff, diff_pct, threshold, triggered, possible_causes: [...], note: "待 RM 查證"}`；比對年度用最近完整年度 2025（X-02 用 2025 vs 2024；X-07 用 2026-09～11 vs 2025-12～2026-08）。
- `need.py`：`compute_need(fin_latest, fin_prev, vat_annual, has_x01_x02, short_debt_bank, short_debt_other, requested, policy, case, other_loans_total, bank_loans_total) -> dict`；`estimate_credit_need(store, case_id, case_override=None) -> {steps: [{step, label, value, formula}], forecast_revenue, revenue_basis: "financials"|"vat_401", cycle_days, wc_need, existing_short_debt, safe_cash, excess_cash, wc_cap, requested, request_to_cap, loan_to_revenue, dscr (中長期才有，否則 null), assumptions}`（README 13.5.4 的公式；有 X-01 或 X-02 時 `forecast_revenue`＝2025 年 401 銷項合計×(1＋min(成長, growth_cap))，成長也用 401 算）。
- `collateral.py`：`evaluate_collateral(store, case_id, case_override=None) -> {items: [{collateral_id, type, appraised_value, ltv, loan_value}], collateral_loan_value, sme: {eligible, category, reason}, sme_guarantee_requested, guarantee_ratio, guaranteed_amount, coverage_ratio, guarantors: [遮罩過]}`。
- `limits.py`：`related_limits(store, case_id, amount, secured, policy=None) -> {checks: [{kind, limit, total_with_case, ok}], ok}`（同一人、同一關係人、同一關係企業；含本案）。
- `scoring.py`：`score_credit(store, case_id, results: dict) -> {scores: {people|purpose|payment|protection|perspective: {score, weight, items: [{item, points, reason, fact}]}}, total, rating, rate_band: [lo, hi]}`（`results` 放 financials、crossval、need、collateral、external 的結果）。
- `approval.py`：`approval_level(policy, amount, secured, rating) -> str`。
- `terms.py`：`propose_terms(store, case_id, amount, need, score, case_override=None, conditions=None, tenor_months=None) -> {amount, tenor_months, repayment, rate_band, conditions: [...], approval_level, note: "建議，不是核准"}`（amount 超過 `wc_cap`×1.5 照樣回，交給合規擋）。
- `compliance.py`（**純程式，不 import LLM 閘道或模型 SDK**，T-HN-056）：`check_credit_compliance(ci: dict, store) -> {rule_version, checked_at, case_id, results: [{rule_id, title, severity, status, message, evidence, basis}], block_count, warn_count, blocks, warns}`（跟 B 相同格式）。`ci` 的欄位：`case`（套過 override）、`borrower`、`documents`、`external`、`crossval`、`need`、`collateral`、`score`、`terms`、`related`、`sections: {section_id: {text, addresses}}`、`cover_text`、`recorded_findings`（報告第 6 段表格存的疑點）、`review_questions: [{question_id, severity, answered}]`、`facts: [float]`、`checked_at`。R-C03：每個 high／medium 疑點都要在 `c6_findings` 的 `addresses` 裡，而且 `recorded_findings` 的代號、嚴重度、a／b 數值跟 `crossval` 重算的一樣；R-C11：`terms.approval_level` 等於依最終金額、擔保、評等算出的層級，且段落文字提到的核決層級名稱不能是別的；R-C12：`review_questions` 沒有題目時不觸發（還沒審查），有 high 沒回覆 → BLOCK；R-C13：用 `wealth.numbers.untraced_numbers` 對每段文字；R-C14：禁用語（否定語境例如「不代表已核准」不算）、`cover_text` 要含 `ai_disclaimer`、所有文字不能有 `UNMASKED_RE` 命中。
- `reviewer.py`：`rule_questions(view: dict, policy) -> [{question_id: "Q1", severity, section_id, question, evidence: [{label, value}]}]`（每個 high 疑點一題 high、medium 疑點一題、DSO 拉長一題、營授比或額度偏高一題、聯徵 WARN 一題；介於 min～max；數字從 view 帶入）；`parse_llm_questions(text) -> list`（驗 JSON、欄位、嚴重度）。`view` 是報告的唯讀快照（`report.reviewer_view()`）。

## 5. 報告與流程（主對話）

- `backend/app/credit/report.py`：`CreditReport`（`kind="credit"`、`report_id`＝`CRM-20261130-001`、`case_id`、`customer_id`、`borrower_name`、`rm_name`、`status`（`draft`／`pending_review`（待審查部審查）／`approved`／`conditional`／`returned`）、`sections`、`results`（各工具最新結果）、`case_override`、`fact_values`、`citations`、`compliance_history`、`review_questions`（含 RM 回覆）、`revision_round`、`edits_since_check`、`review`、`review_history`）；`public()` 的形狀跟 B 一樣（多 `kind`、`case_id`、`review_questions`），前端共用面板。段落：`c0_cover`、`c1_summary`、`c2_borrower`、`c3_business`、`c4_financials`、`c5_relationship`、`c6_findings`、`c7_need`、`c8_repayment`、`c9_collateral`、`c10_score`、`c11_risks`、`c12_terms`、`c13_compliance`、`c14_review`、`c15_appendix`。
- `backend/app/credit/workbench.py`：跟 `wealth/workbench.py` 同樣的 `report(ctx)`、`record(ctx, tool, result, section_data)`。
- 工具（`backend/app/tools/`）：`get_credit_case`、`get_borrower_profile`、`check_documents`、`get_external_checks`、`analyze_financials`、`analyze_bank_relationship`、`cross_validate`、`estimate_credit_need`、`evaluate_collateral`、`score_credit`、`propose_terms`、`check_credit_compliance`、`request_ai_review`、`answer_review_question`（撰寫 Agent 呼叫一律拒絕，T-HN-048）、`submit_credit_case`（需確認）、`update_credit_case`（RM 在對話中說「改成定存質押」時，Agent 用它記下 `case_override`；不動資料檔）；`write_section` 依 `report.kind` 分派。
- 流程：`backend/app/workflows/credit_memo/`（`__init__.py` 定義 `WORKFLOW`、`prompts.py`、`reviewer_prompt.py`）。
- AI 審查員：`request_ai_review` 用 `reviewer_prompt` 經 LLM 閘道跑一次，**工具清單是空的（唯讀，只看 `reviewer_view()`）**，回 JSON；mock 或格式不合時用 `reviewer.rule_questions()` 並標 `source: "rules"`。題目寫進報告與 `review_questions` 事件。
- API（`backend/app/api_credit.py`）：README 13.6.1。RM 回覆 → 寫進第 14 段、稽核紀錄 → 自動重跑合規檢查。
- mock：`backend/app/llm/providers/mock_credit.py`（工具清單有 `check_credit_compliance` 時走這裡），三條劇本照 README 13.7。
- 前端：流程選單多「流程 A：授信報告 Agent」；左側案件清單；右側分頁「步驟」「報告」「合規檢查」「審查員提問」；身分選單 RM／審查部（P1）。

## 6. 順序

1. 主對話：README、PROGRESS、本計畫 → commit；開 C1、C2。
2. 主對話（同時）：`CreditReport`、工具外殼、流程、提示詞、API、前端、mock 劇本（對介面寫）。
3. 合併 C1、C2 → 接上 → 端到端測試 T-HN-039、048、049、053～055 → docker＋headless Chrome → commit、push、部署、T-HN-007。
4. 有時間：P1（F-70 審查部、F-73 匯出）；demo 腳本。
