// F-81 網站外框：白色導覽列（logo、首頁／財管建議書／授信報告／知識庫／帳號管理〔管理員〕、使用者按鈕）。
// F-242：頁尾拿掉（「前往官方網站」移到使用者選單），底部留白改由 .shell-main 的 padding-bottom 留
// F-321／F-322（第四份）：導覽列 80px；logo 絕對定位在最左、使用者按鈕在最右，導覽項目左緣對齊內容區（shell.css 的 --content-max）。
import type { ReactNode } from "react";
import { useAuth } from "../auth/AuthContext";
import { LogoLockup } from "../auth/Logo";
import { UserMenu } from "../auth/UserMenu";
import { href, ROUTES, type Route, type RouteName } from "../router";

/** 導覽列的項目（沒權限的模組不顯示；首頁卡片才顯示灰色） */
const NAV: RouteName[] = ["home", "wealth", "credit", "intake", "marketing", "compliance", "research", "service_qa", "kb", "admin_users"];

export function AppShell({ route, fill, flash, onCloseFlash, children }: {
  route: Route;
  /** 工作台／知識庫頁：外框＝一個畫面高，裡面各區自己捲動 */
  fill: boolean;
  /** 一次性提示（例如沒權限被導回首頁） */
  flash?: string;
  onCloseFlash?: () => void;
  children: ReactNode;
}) {
  const { can } = useAuth();
  const items = NAV.filter((n) => {
    const m = ROUTES[n].module;
    return !m || can(m);
  });
  return (
    <div className={`shell${fill ? " shell-fill" : ""}`}>
      <header className="shell-nav">
        <a className="shell-brand" href={href("home")} aria-label="金融 AI 工作台 首頁">
          <LogoLockup />
        </a>
        <nav className="shell-links" aria-label="主要功能">
          {items.map((n) => (
            <a key={n} href={href(n)} className={route.name === n ? "active" : ""} aria-current={route.name === n ? "page" : undefined}>
              {ROUTES[n].label}
            </a>
          ))}
        </nav>
        <div className="shell-user">
          <UserMenu />
        </div>
      </header>
      {flash && (
        <div className="shell-flash" role="status">
          <span>{flash}</span>
          <button type="button" onClick={onCloseFlash} aria-label="關閉">✕</button>
        </div>
      )}
      <main className="shell-main">{children}</main>
    </div>
  );
}
