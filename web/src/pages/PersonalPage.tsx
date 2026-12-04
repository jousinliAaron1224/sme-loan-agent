// 官網個人端 #/personal（F-224，變更文件 6.3）：骨架頁，三張「即將推出」卡片（與企業端 #/business 同一套 .site-svc 卡片版型）；名稱暫定，下一份變更文件再填內容。
import type { ReactNode } from "react";
import { IconHourglass, IconPulse, IconTransfer } from "../site/Icons";

const SOON: { icon: ReactNode; title: string; desc: string }[] = [
  { icon: <IconPulse size={48} />, title: "理財健檢", desc: "看清楚收支、資產與風險，AI 幫你整理重點" },
  { icon: <IconHourglass size={48} />, title: "退休試算", desc: "算算退休要準備多少、現在每月該存多少" },
  { icon: <IconTransfer size={48} />, title: "帳戶與轉帳", desc: "查餘額、看明細、轉帳前再確認一次" },
];

export function PersonalPage() {
  return (
    <div className="site-page site-personal-page">
      <h1>個人金融</h1>
      <p className="site-lead">把日常的錢和未來的計畫交給 AI 先整理，重要的決定再跟行員確認。</p>
      <div className="site-svc-grid">
        {SOON.map((c) => (
          <div key={c.title} className="site-svc site-svc-soon" aria-disabled="true">
            <span className="site-svc-icon">{c.icon}</span>
            <span className="site-svc-title">{c.title}</span>
            <span className="site-svc-desc">{c.desc}</span>
            <span className="site-svc-badge">即將推出</span>
          </div>
        ))}
      </div>
      <p className="site-building">建置中</p>
    </div>
  );
}
