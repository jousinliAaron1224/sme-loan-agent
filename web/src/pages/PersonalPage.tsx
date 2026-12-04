// 官網個人端 #/personal（F-224），沿用官網服務卡片樣式。
import { IconArrow, IconChat, IconLoan, IconPulse, IconTransfer } from "../site/Icons";

const SERVICES = [
  { path: "loan", icon: IconLoan, title: "個人信貸", desc: "比較還款壓力與貸款方案，準備個人信貸申請。", action: "開始試算" },
  { path: "checkup", icon: IconPulse, title: "理財健檢", desc: "預估月底結餘，試算調整支出後多久能達成存款目標。", action: "開始健檢" },
  { path: "accounts", icon: IconTransfer, title: "帳戶與支出", desc: "查餘額、看每日花費，整理訂閱和固定扣款。", action: "查看帳本" },
];

export function PersonalPage() {
  return (
    <div className="site-page site-personal-page">
      <h1>個人金融</h1>
      <p className="site-lead">請選擇您要辦理的業務</p>
      <div className="site-svc-grid">
        {SERVICES.map(({ path, icon: Icon, title, desc, action }) => (
          <a className="site-svc" key={path} href={`#/personal/${path}`}>
            <span className="site-svc-icon"><Icon size={48} /></span>
            <span className="site-svc-title">{title}</span>
            <span className="site-svc-desc">{desc}</span>
            <span className="site-svc-go">{action} <IconArrow /></span>
          </a>
        ))}
        <a className="site-svc" href="#/other">
          <span className="site-svc-icon"><IconChat size={48} /></span>
          <span className="site-svc-title">其他業務</span>
          <span className="site-svc-desc">其他存款、匯款、外匯或一般問題，直接與 AI 金融夥伴對話</span>
          <span className="site-svc-go">開始辦理 <IconArrow /></span>
        </a>
      </div>
    </div>
  );
}
