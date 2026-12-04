// 官網主程式（F-221）：外框（F-225）＋四個頁面（首頁、個人、企業、其他＝AI 小幫手 F-261）。不用登入；只呼叫公開 API（鐵律 30）。
// 企業端分兩層：#/business＝服務卡片（BusinessPage），#/business/<模組 id>＝該模組的對話與工作頁（CustomerApp）。
import { useEffect, useMemo } from "react";
import { CustomerApp } from "./business/CustomerApp";
import { GuideHandoffBar } from "./business/GuideHandoffBar";
import { OtherPage } from "./other/OtherPage";
import { BusinessPage } from "./pages/BusinessPage";
import { HomePage } from "./pages/HomePage";
import { PersonalPage } from "./pages/PersonalPage";
import { AccountsPage } from "./personal/AccountsPage";
import { CheckupPage } from "./personal/CheckupPage";
import { scopeFrom, selectionsFrom } from "./personal/finance";
import { useRoute, type Route } from "./router";
import { SiteShell } from "./site/SiteShell";

export function App() {
  const route = useRoute();
  const hub = route.name === "business" && route.path.replace(/\/$/, "") === "/business";
  useEffect(() => {
    if (route.name !== "business" || hub) window.scrollTo(0, 0);
  }, [route.name, hub]);
  return (
    <SiteShell current={route.name}>
      {route.name === "business" ? (
        <>
          {/* F-265：AI 小幫手帶過來的需求摘要（組員的 CustomerApp 不改） */}
          <GuideHandoffBar />
          {hub ? <BusinessPage /> : <CustomerApp key={route.path} start={route.path.split("/")[2]} />}
        </>
      ) : route.name === "personal" ? (
        <PersonalRoute route={route} />
      ) : route.name === "other" ? (
        <OtherPage />
      ) : (
        <HomePage />
      )}
    </SiteShell>
  );
}

function PersonalRoute({ route }: { route: Route }) {
  const scope = useMemo(() => scopeFrom(route.params), [route.params]);
  const scopeKey = JSON.stringify(scope);
  // 用大括號：新版 Chromium 的 scrollTo 會回傳 Promise，直接當 effect 回傳值會在離開頁面時被當成 cleanup 呼叫而白畫面
  useEffect(() => { window.scrollTo(0, 0); }, [route.path]);
  switch (route.path.replace(/\/$/, "")) {
    case "/personal/loan":
      return <CustomerApp personalLoan financeScope={scope} />;
    case "/personal/accounts":
      return <AccountsPage key={scopeKey} initialScope={scope} />;
    case "/personal/checkup":
      return <CheckupPage key={scopeKey + (route.params.selected ?? "")} scope={scope} selected={selectionsFrom(route.params.selected)} />;
    default:
      return <PersonalPage />;
  }
}
