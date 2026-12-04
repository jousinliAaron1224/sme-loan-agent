// 官網共用外框（F-225）：頂部導覽（logo＋「AI 金融夥伴」、分頁「個人」「企業」「其他」（F-260）、右邊「回首頁」；窄螢幕漢堡選單）＋頁尾。
// F-250：首頁（#/）導覽只留 logo＋產品名，不顯示分頁、「回首頁」與漢堡選單。F-252：頁尾只留「行員後台 →」（/staff/）。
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
  const isHome = current === "home";
  return (
    <div className={`site site-${current}`}>
      <header className="site-nav">
        <a className="site-home-link" href="#/" aria-label="AI 金融夥伴首頁">
          <LogoLockup />
        </a>
        {!isHome && (
        <button
          className="site-burger"
          aria-label={open ? "關閉選單" : "開啟選單"}
          aria-expanded={open}
          onClick={() => setOpen((v) => !v)}
        >
          {open ? <IconClose /> : <IconMenu />}
        </button>
        )}
        {!isHome && (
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
        )}
      </header>
      <main className="site-main">{children}</main>
      <footer className="site-footer">
        <a href="/staff/">行員後台 →</a>
      </footer>
    </div>
  );
}
