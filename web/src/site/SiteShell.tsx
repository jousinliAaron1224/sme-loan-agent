// 官網共用外框（F-225）：頂部導覽（logo＋「AI 金融夥伴」、分頁「個人」「企業」「其他」（F-260）、右邊「回首頁」；窄螢幕漢堡選單）＋頁尾。
// 行員入口只放頁尾小字（/staff/，後台）。
import { useEffect, useState, type ReactNode } from "react";
import { LogoLockup } from "../brand/Logo";
import type { RouteName } from "../router";
import { IconClose, IconMenu } from "./Icons";

const TABS: { name: RouteName; label: string; href: string }[] = [
  { name: "personal", label: "個人", href: "#/personal" },
  { name: "business", label: "企業", href: "#/business" },
  { name: "other", label: "其他", href: "#/other" },
];

export function SiteShell({ current, children }: { current: RouteName; children: ReactNode }) {
  const [open, setOpen] = useState(false);
  useEffect(() => setOpen(false), [current]);
  return (
    <div className={`site site-${current}`}>
      <header className="site-nav">
        <a className="site-home-link" href="#/" aria-label="AI 金融夥伴首頁">
          <LogoLockup />
        </a>
        <button
          className="site-burger"
          aria-label={open ? "關閉選單" : "開啟選單"}
          aria-expanded={open}
          onClick={() => setOpen((v) => !v)}
        >
          {open ? <IconClose /> : <IconMenu />}
        </button>
        <nav className={open ? "site-menu open" : "site-menu"}>
          {TABS.map((t) => (
            <a
              key={t.name}
              href={t.href}
              className={current === t.name ? "site-tab on" : "site-tab"}
              aria-current={current === t.name ? "page" : undefined}
            >
              {t.label}
            </a>
          ))}
          <a className="site-back" href="#/">回首頁</a>
        </nav>
      </header>
      <main className="site-main">{children}</main>
      <footer className="site-footer">
        <span>示範系統，所有客戶與資料皆為虛構</span>
        <a href="/staff/">行員後台 →</a>
      </footer>
    </div>
  );
}
