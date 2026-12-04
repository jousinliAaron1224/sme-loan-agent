# 給組員：客戶端整合進主網站的約定

官網分站後，企業工作台在 `/#/business`，個人信貸在 `/#/personal/loan`。兩者共用 `web/src/business/` 的對話與表單元件，分別連到 `/api/partner/customer` 與 `/api/partner/personal-loan`。個人送件確認使用確認卡的 `action` 和 `params`，客戶頁收到案號後留在案件進度。

後台依既有銀行端 token 契約取件，見 [個人信貸案件交接](../後台交接/個人信貸案件.md)。

## 原客戶端搬移約定

主網站（`banking-agent-hackathon`）會把你的 repo 程式**照抄**進來（後端在 `backend/app/partner/`、前端在 `frontend/src/partner/`、資料在 `data/partner/`），同一個網址、同一個 GitHub 交件。請照這幾點做，之後再整合時才不用改來改去：

1. **API 路徑**：主網站把你的 `/api/x` 掛成 `/api/partner/x`。前端呼叫 API 時請集中在一個檔（例如 `api.ts`）、路徑前綴寫成一個常數，方便整合。
2. **路由**：前端路由用 hash（`#/...`）或元件內部狀態；主網站會放在 `#/customer` 底下。
3. **樣式**：全域樣式（`body`、`:root`、元素選擇器）盡量包在一個根 class 底下，避免影響行員端。
4. **模型呼叫**：主網站一律走自己的 LLM 閘道；你的 mock 回覆會搬進主網站的 mock provider。請維持「沒網路也能 demo」（mock 劇本）。
5. **不要放金鑰**：`.env` 不進 git，只放 `.env.example`（名稱、值空白）。
6. **外觀**：紅白配色（主色 `#C8161D`、深紅 `#9F1218`、淺粉 `#FDECEC`、底色 `#F6F6F7`），logo 用主網站的 `frontend/public/logo.svg`；字體 `"Noto Sans TC", "PingFang TC", "Microsoft JhengHei", system-ui`。
7. **示範資料**：客戶姓名一律加「（虛構）」；想跟行員端同一批人（例如王建民 W001、匠心木作 CR-001），跟 Brian 說。
8. **要跳回行員端**：連結寫 `#/login`（行員登入）或 `#/`（入口頁）。
9. **推上去就好**：在你的 repo 的 `main` 推 commit；Brian 每幾個小時整合一次。`main` 保持可以建置。
