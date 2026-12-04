# data：模擬資料說明

全部為虛構示範資料。資料裡的「（虛構）」字樣保留在檔案中，**畫面顯示時去掉**（核心原則 no etra note）。

## credit/（自舊專案複製，as_of 2026-11-30）
每個檔案格式為 `{note, as_of, items: [...]}`（policy_credit.json 除外）。

- `borrowers.json`：B001–B010。`customer_id, name, tax_id, founded_year, capital, employees, industry_code, industry_label, industry_doc, sme_category(manufacturing/other), responsible_person, shareholders, related_companies, same_related_parties, is_sme`
- `cases.json`：CR-001–CR-010（對應 B010, B006, B002, B001, B003, B004, B005, B007, B008, B009）。`requested_amount, facility_type, purpose_code, purpose_text, tenor_months, repayment, secured, collateral_ids, guarantors, sme_guarantee_requested, documents_received(D01–D10), applied_on, status`
- `financials_3y.json`：每家 3 年。`year, source, revenue, cogs, opex, depreciation, interest_expense, net_income, cash, receivables, inventory, ...`
- `vat_401.json`：401 雙月申報。`year, bimonth, period, sales, purchases`
- `account_monthly.json`：存摺月資料。`month, inflow, outflow, end_balance, avg_daily_balance`
- `jcic_mock.json`：模擬聯徵。`other_bank_loans, overdue_12m, bounced_checks_12m, rejected_account, inquiries_3m, responsible_person`
- `external_mock.json`：登記變更、訴訟、裁罰、新聞
- `collateral.json`：擔保品（估價、順位）
- `policy_credit.json`：內規參數。重點：`documents`（D01–D10 與需附條件）、`crossval`（交叉比對門檻）、`sme_guarantee_ratio`、`sme_criteria`、`score_weights`、`rating_table`、`ai_disclaimer`、`banned_phrases`

## kb/
授信內規 KB-CR-01–08、法規摘要 KB-REG-01/02/04/06/07、產業概況 KB-IND-01–05。Markdown 附 front matter（doc_id、title、version）。引用出處時用 doc_id。

## products/
- `products.json`：示範貸款方案目錄（名稱、利率為示範值；信保成數與手續費區間參考公開資料）。
- `documents_plain.json`：D01–D10 的白話名稱與取得方式。
