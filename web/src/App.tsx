// 官網主程式（F-221）：外框（F-225）＋三個頁面。不用登入；只呼叫公開 API（鐵律 30）。
import { useEffect } from "react";
import { CustomerApp } from "./business/CustomerApp";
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
      {route.name === "business" ? <CustomerApp /> : route.name === "personal" ? <PersonalPage /> : <HomePage />}
    </SiteShell>
  );
}
