import Customer from "./pages/Customer";
import { UiProvider } from "./ui";

/** 入口：#/customer 與 #/customer/sme-loan 都進客戶端（目前只有企業貸款模組）。 */
export default function App() {
  return <UiProvider><Customer /></UiProvider>;
}
