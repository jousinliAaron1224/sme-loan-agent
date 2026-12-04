// 官網主程式（F-221）：外框（F-225）＋四個頁面（首頁、個人、企業、其他＝AI 小幫手 F-261）。不用登入；只呼叫公開 API（鐵律 30）。
// 企業端分兩層：#/business＝服務卡片（BusinessPage），#/business/<模組 id>＝該模組的對話與工作頁（CustomerApp）。
import { useEffect } from "react";
import { CustomerApp } from "./business/CustomerApp";
import { GuideHandoffBar } from "./business/GuideHandoffBar";
import { GuideFab } from "./other/GuideFab";
import { OtherPage } from "./other/OtherPage";
import { BusinessPage } from "./pages/BusinessPage";
import { HomePage } from "./pages/HomePage";
import { PersonalPage } from "./pages/PersonalPage";
import { useRoute } from "./router";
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
        <PersonalPage />
      ) : route.name === "other" ? (
        <OtherPage />
      ) : (
        <HomePage />
      )}
      {/* F-275：個人、企業頁右下角「問 AI 小幫手」 */}
      {(route.name === "personal" || route.name === "business") && <GuideFab key={route.name} page={route.name} />}
    </SiteShell>
  );
}
