# data/partner 來源

官網個人信貸新增 `personal-loan/policy.json`，內容是這個 repo 的 Demo 條件與固定案例。前端沿用分站後的 `web/src/business/` 工作台元件，企業方案及資料來源仍依下表。

`personal-finance/ledger.json` 記錄陳小安（虛構）的示範交易。帳戶類型及期初餘額沿用 `data/seed/accounts.json` 的 P001 範例，末四碼與交易由此帳本指定。資料期間為 2026-09-01 至 2026-11-15，個人帳本、健檢及信貸帶入皆使用此來源。

客戶端（AI 金融夥伴）照抄自組員的 repo，成為主網站的一部分（docs/plan-customer-sync.md）。

| 項目 | 值 |
|---|---|
| 來源 repo | https://github.com/jousinliAaron1224/sme-loan-agent（main） |
| 來源 commit | `7b59d45`（12/4 12:00 版） |
| 搬移日期 | 2026-12-04 |

## 對照

| 來源 | 本 repo |
|---|---|
| `backend/app/`（package `app`） | `backend/app/partner/`（package `app.partner`）；`main.py` → `api.py` 的 router（`/api/x` → `/api/partner/x`） |
| `backend/app/llm/providers/mock_provider.py` | `backend/app/llm/providers/mock_partner.py` |
| `backend/app/llm/providers/anthropic_provider.py`、`bedrock_provider.py` | 刪除，改走本 repo 的 LLM 閘道（`app/partner/llm/gateway.py` 轉接） |
| `backend/tests/` | `backend/tests/test_partner_engine.py`、`test_partner_flow.py` |
| `data/`（credit、products、kb、demo） | `data/partner/`（同結構；`runtime/` 不進版控） |
| `templates/`（README、下載腳本） | `data/partner/templates/` |
| `/sources/{檔名}` 靜態檔 | `GET /api/partner/source-images/{檔名}` |

環境變數：`PARTNER_DATA_DIR`（預設 `data/partner`）、`PARTNER_RUNTIME_DIR`（預設 `data/partner/runtime`）、`BANK_MODE`／`BANK_TOKEN`（同來源）。

沒搬：`scripts/make_source_docs.py`（重產憑證圖，需要 pillow；圖已在 `demo/sources/`）、`reference/`、`docs/`。
下次「整合客戶端」：比對來源 repo 新 commit 與上表，再照抄一次，更新本檔的 commit 與日期。
