// 客戶端（組員的「AI 金融夥伴」企業貸款前端）照抄進本 repo，主程式在路由 #/customer 整頁顯示，不用登入。
// 來源：組員客戶端 repo frontend/src/（App.tsx、main.tsx、pages、components、ui.tsx、api.ts、types.ts、styles.css），commit 7b59d45。
// 本 repo 的改動（其餘照抄，之後組員更新時再照抄一次、比對來源 commit）：
//   1. App.tsx + main.tsx → 本檔 CustomerApp（沒有 props），外面包一層 .partner-root。
//   2. api.ts：/api/x → /api/partner/x（一般 fetch，不用行員 token）；憑證圖檔 /sources/<檔> → SOURCE_IMG_BASE；錯誤訊息也讀 FastAPI 的 detail。
//   3. styles.css → partner.css：選擇器全收進 .partner-root、@keyframes 加 pt- 前綴，不影響行員端；檔尾擋住行員端同名 class。
//   4. 頁首加「行員登入」→ #/login、「回入口」→ #/。
//   5. Evidence.tsx 判斷彈窗時只看 .partner-root 裡的 .scrim。
// 註：檔內的 F-40／F-41／F-42 是組員 repo 的功能編號，不是本 repo 的。
import { EvidenceProvider } from "./components/Evidence";
import Customer from "./pages/Customer";
import { UiProvider } from "./ui";
import "./partner.css";

export function CustomerApp() {
  // 憑證檢視器在最外層：表單視窗與側欄裡的數字也要能點
  return (
    <div className="partner-root">
      <EvidenceProvider>{(viewer) => <UiProvider><Customer viewer={viewer} /></UiProvider>}</EvidenceProvider>
    </div>
  );
}
