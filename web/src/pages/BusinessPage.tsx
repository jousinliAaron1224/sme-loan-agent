// 官網企業端首頁 #/business：四項服務卡片（版型同個人端 #/personal）；點卡片進 #/business/<模組 id>，由 CustomerApp 開啟該模組的對話。
// 目前有進行中的對話時，該服務的卡片標「填寫中」。
import { useEffect, useState, type ReactNode } from "react";
import { BIZ_SERVICES } from "../business/services";
import { IconArrow, IconBank, IconLoan, IconPayroll, IconShip } from "../site/Icons";

const ICON: Record<string, ReactNode> = {
  "sme-loan": <IconLoan size={32} />,
  "biz-account": <IconBank size={32} />,
  payroll: <IconPayroll size={32} />,
  "trade-lc": <IconShip size={32} />,
};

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
      <p className="site-lead">選擇要辦理的業務，AI 一次問一題、逐步整理資料，送出前由您確認，再交由本行人員辦理。</p>
      <div className="site-svc-grid">
        {BIZ_SERVICES.map((c) => (
          <a key={c.id} className="site-svc" href={`#/business/${c.id}`}>
            <span className="site-svc-icon">{ICON[c.id]}</span>
            <span className="site-svc-title">{c.title}</span>
            <span className="site-svc-desc">{c.desc}</span>
            <span className="site-svc-go">開始辦理 <IconArrow /></span>
            {current === c.id && <span className="site-svc-badge">填寫中</span>}
          </a>
        ))}
      </div>
    </div>
  );
}
