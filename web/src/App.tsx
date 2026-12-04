// 官網主程式（F-221）：外框（F-225）＋四個頁面（首頁、個人、企業、其他＝AI 小幫手 F-261）。不用登入；只呼叫公開 API（鐵律 30）。
import { useEffect } from "react";
import { CustomerApp } from "./business/CustomerApp";
import { GuideHandoffBar } from "./business/GuideHandoffBar";
import { GuideFab } from "./other/GuideFab";
import { OtherPage } from "./other/OtherPage";
import { HomePage } from "./pages/HomePage";
import { PersonalPage } from "./pages/PersonalPage";
import { useRoute } from "./router";
import { SiteShell } from "./site/SiteShell";

export function App() {
  const route = useRoute();
  useEffect(() => {
    if (route.name !== "business") window.scrollTo(0, 0);
  }, [route.name]);
  return (
    <SiteShell current={route.name}>
      {route.name === "business" ? (
        <>
          {/* F-265：AI 小幫手帶過來的需求摘要（組員的 CustomerApp 不改） */}
          <GuideHandoffBar />
          <CustomerApp />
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
