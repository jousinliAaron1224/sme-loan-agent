// 官網首頁 #/（F-222、F-260，README 20.2／變更文件 6.1）：大標「Banking AI Agent：打造個人化銀行業務服務流程」（使用者 12/4 指定；F-251 放大）＋三張一樣大的卡片「個人」「企業」「其他」；副標與三個特色已刪（F-251）。
// 卡片文字暫定：個人端內容定案後跟著改；企業端照組員實際有的功能寫。
import type { ReactNode } from "react";
import { IconArrow, IconBuilding, IconChat, IconPerson } from "../site/Icons";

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

export function HomePage() {
  return (
    <div className="site-page site-hero">
      <h1>
        <span className="site-hero-en">Banking AI Agent</span>
        <span className="site-hero-zh">打造個人化銀行業務服務流程</span>
      </h1>
      <i className="site-hero-rule" aria-hidden="true" />
      <div className="site-doors">
        <Door href="#/personal" icon={<IconPerson size={40} />} title="個人" desc="理財規劃、退休試算、帳戶與轉帳" cta="我是個人客戶" />
        <Door href="#/business" icon={<IconBuilding size={40} />} title="企業" desc="企業貸款、企業開戶、薪資轉帳、進口開狀" cta="我是企業客戶" />
        <Door href="#/other" icon={<IconChat size={40} />} title="其他" desc="不確定要找什麼？跟 AI 小幫手聊聊，幫您找到對的服務" cta="問問 AI 小幫手" />
      </div>
    </div>
  );
}
