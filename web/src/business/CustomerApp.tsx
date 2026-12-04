// 官網企業端（F-223，路由 #/business，不用登入）：組員的「AI 金融夥伴」企業貸款前端。
// 來源：組員客戶端 repo frontend/src/（App.tsx、main.tsx、pages、components、ui.tsx、api.ts、types.ts、styles.css），commit 7b59d45，
//       先照抄進本 repo frontend/src/partner/，再整個複製到 web/src/business/（官網與後台分站）。
// 相對組員原版的改動（其餘照抄，之後組員更新時再照抄一次、比對來源 commit）：
//   1. App.tsx + main.tsx → 本檔 CustomerApp，外面包一層 .business-root（原 .partner-root）。
//   2. api.ts：/api/x → /api/partner/x（一般 fetch，不用行員 token）；憑證圖檔 /sources/<檔> → SOURCE_IMG_BASE；錯誤訊息也讀 FastAPI 的 detail。
//   3. styles.css → business.css：選擇器全收進 .business-root、@keyframes 加 pt- 前綴；檔尾擋住同名 class；高度扣掉官網導覽列。
//   4. 頁首右邊只放「回首頁」→ #/（行員入口只在官網頁尾）；品牌連結 → #/business。
//   5. Evidence.tsx 判斷彈窗時只看 .business-root 裡的 .scrim。
//   6. 外面由官網外框（web/src/site/）套頂部導覽與頁尾。
//   7. F-320：pages/Customer.tsx 頁首拿掉「示範資料」標籤。
//   8. 企業服務首頁（#/business）點卡片進來時帶 start＝模組 id，Customer 依 services.ts 開啟該模組。
// 註：檔內的 F-40／F-41／F-42 是組員 repo 的功能編號，不是本 repo 的。
import type { Scope } from "../personal/finance";
import { EvidenceProvider } from "./components/Evidence";
import { PERSONAL_LOAN_PATH } from "./api";
import Customer from "./pages/Customer";
import { UiProvider } from "./ui";
import "./business.css";

export function CustomerApp({ start, personalLoan = false, financeScope }: { start?: string; personalLoan?: boolean; financeScope?: Scope }) {
  // 憑證檢視器在最外層：表單視窗與側欄裡的數字也要能點
  return (
    <div className="business-root">
      <EvidenceProvider>{(viewer) => (
        <UiProvider customerPath={personalLoan ? PERSONAL_LOAN_PATH : "/customer"}>
          <Customer viewer={viewer} start={start} personalLoan={personalLoan} financeScope={financeScope} />
        </UiProvider>
      )}</EvidenceProvider>
    </div>
  );
}
