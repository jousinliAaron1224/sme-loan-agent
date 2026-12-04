// 官網首頁 #/（F-222、F-260，README 20.2／變更文件 6.1）：大標、副標、三張一樣大的卡片「個人」「企業」「其他」、三個特色。
// 卡片文字暫定：個人端內容定案後跟著改；企業端照組員實際有的功能寫。
import type { ReactNode } from "react";
import { IconArrow, IconBuilding, IconChat, IconCheckPerson, IconPerson, IconSource, IconUnlock } from "../site/Icons";

function Door({ href, icon, title, desc, cta }: { href: string; icon: ReactNode; title: string; desc: string; cta: string }) {
  return (
    <a className="site-door" href={href}>
      <span className="site-door-icon">{icon}</span>
      <span className="site-door-title">{title}</span>
      <span className="site-door-desc">{desc}</span>
      <span className="site-door-cta">
        {cta} <IconArrow />
      </span>
    </a>
  );
}

const FEATURES: { icon: ReactNode; text: string }[] = [
  { icon: <IconCheckPerson />, text: "AI 先整理、人再確認" },
  { icon: <IconSource />, text: "每個數字都有出處" },
  { icon: <IconUnlock />, text: "不用登入就能體驗" },
];

export function HomePage() {
  return (
    <div className="site-page site-hero">
      <h1>你的 AI 金融夥伴，一起把錢的事情辦好</h1>
      <p className="site-lead">從理財規劃到企業融資，AI 先幫你整理、行員再幫你確認</p>
      <div className="site-doors">
        <Door href="#/personal" icon={<IconPerson size={40} />} title="個人" desc="理財規劃、退休試算、帳戶與轉帳" cta="我是個人客戶" />
        <Door href="#/business" icon={<IconBuilding size={40} />} title="企業" desc="貸款申請、文件準備、送件前體檢、進度追蹤" cta="我是企業客戶" />
        <Door href="#/other" icon={<IconChat size={40} />} title="其他" desc="不確定要找什麼？跟 AI 小幫手聊聊，幫你找到對的服務" cta="問問 AI 小幫手" />
      </div>
      <ul className="site-features">
        {FEATURES.map((f) => (
          <li key={f.text}>
            {f.icon}
            <span>{f.text}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}
