import { EvidenceProvider } from "./components/Evidence";
import Customer from "./pages/Customer";
import { UiProvider } from "./ui";

/** 入口：#/customer 與 #/customer/sme-loan 都進客戶端（目前只有企業貸款模組）。 */
export default function App() {
  // 憑證檢視器在最外層：表單視窗與側欄裡的數字也要能點
  return <EvidenceProvider>{(viewer) => <UiProvider><Customer viewer={viewer} /></UiProvider>}</EvidenceProvider>;
}
