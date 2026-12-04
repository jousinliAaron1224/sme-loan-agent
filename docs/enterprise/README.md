> 組員（企業端）原本 repo 根目錄的 `README.md`，2026-12-04 合併進主 repo 時整份保留在這裡。程式已搬到 `backend/app/partner/`、`frontend/src/partner/`、`data/partner/`；文中的路徑（`backend/app/engine/`、`data/products/` 等）對應到 partner 底下。

# ai-banking-partner：華南 AI 金融夥伴

華南銀行黑客松（AI Banking Agents）作品。一個多模組的銀行 AI Agent，之後會涵蓋個人理財與各類銀行服務。

第一個模組「企業貸款」：幫不懂銀行的中小企業主搞清楚「該申請哪個方案、還缺哪些文件、哪裡會被扣分」，送出後看得到每一步在做什麼。貸款准駁由行員決定。

- 建置指引：[docs/指引_20261204_AI金融夥伴.md](docs/指引_20261204_AI金融夥伴.md)
- 給 Claude Code 的規則：[CLAUDE.md](CLAUDE.md)
- 資料說明：[data/README.md](data/README.md)
- 舊專案參考程式：[reference/README.md](reference/README.md)

全部資料為模擬資料。

執行：`docker compose up --build -d` → http://localhost:3400 。走法見 [docs/demo-script.md](docs/demo-script.md)。

## 資料夾

```
ai-banking-partner/   （原 sme-loan-agent/，待改名）
├── CLAUDE.md / README.md / PROGRESS.md
├── docs/
│   ├── 指引_20261204_AI金融夥伴.md          ← 主要規格
│   ├── changes/        之後的變更文件
│   ├── plans/          Claude Code 的實作計畫
│   └── reference/      舊專案相關文件（UI 回饋、授信報告計畫）
├── data/
│   ├── credit/         10 家虛構企業與申貸案（自舊專案）
│   ├── kb/             授信內規、法規摘要、產業概況（自舊專案）
│   ├── products/       示範貸款方案目錄
│   └── demo/           demo 用檔案
├── templates/          台灣銀行公開表單欄位摘要（銀行文件格式參考）
├── backend/app/        共用：evidence / panels / progress / bank / agent / llm；modules/sme_loan（企業貸款）；engine（計算）
├── frontend/src/       pages / components（憑證檢視器、工作頁、進度軸）
└── reference/          舊專案程式片段（只參考，不 import）
```
