// 官網企業端首頁 #/business：三項服務卡片（進口開狀暫不上卡片）＋「其他業務」（進 #/other AI 對話）（版型同個人端 #/personal）；點卡片進 #/business/<模組 id>，由 CustomerApp 開啟該模組的對話。
// 目前有進行中的對話時，該服務的卡片標「填寫中」。
import { useEffect, useState, type ReactNode } from "react";
import { BIZ_SERVICES } from "../business/services";
import { IconArrow, IconBank, IconChat, IconLoan, IconPayroll, IconShip } from "../site/Icons";

const ICON: Record<string, ReactNode> = {
  "sme-loan": <IconLoan size={48} />,
  "biz-account": <IconBank size={48} />,
  payroll: <IconPayroll size={48} />,
  "trade-lc": <IconShip size={48} />,
};

// 卡片上不顯示的模組（模組本身與 #/business/<id> 仍可用）；進口開狀的位置改放「其他業務」
const HIDDEN = new Set(["trade-lc"]);

export function BusinessPage() {
  const [current, setCurrent] = useState("");
  useEffect(() => {
    let live = true;
    fetch("/api/partner/customer")
      .then((r) => (r.ok ? r.json() : null))
      .then((s) => live && s?.started && setCurrent(s.module_id || ""))
      .catch(() => {});
    return () => { live = false; };
  }, []);
  return (
    <div className="site-page site-business-page">
      <h1>企業金融</h1>
      <p className="site-lead">請選擇您要辦理的業務</p>
      <div className="site-svc-grid">
        {BIZ_SERVICES.filter((c) => !HIDDEN.has(c.id)).map((c) => (
          <a key={c.id} className="site-svc" href={`#/business/${c.id}`}>
            <span className="site-svc-icon">{ICON[c.id]}</span>
            <span className="site-svc-title">{c.title}</span>
            <span className="site-svc-desc">{c.desc}</span>
            <span className="site-svc-go">開始辦理 <IconArrow /></span>
            {current === c.id && <span className="site-svc-badge">填寫中</span>}
          </a>
        ))}
        {/* 其他業務：取代進口開狀的位置；不是 CustomerApp 的模組，直接進 #/other 的 AI 小幫手對話 */}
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
