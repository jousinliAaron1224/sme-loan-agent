// hash 路由（README 14.1，不加 react-router）：#/home、#/wealth?customer=W002、#/kb?doc=KB-POL-02&hl=...
import { useEffect, useState } from "react";
import type { ModuleId } from "./auth/types";

export type RouteName = "login" | "home" | "wealth" | "credit" | "compliance" | "marketing" | "research" | "service_qa" | "kb" | "account" | "admin_users" | "retail" | "intake";

export interface Route {
  name: RouteName;
  params: Record<string, string>;
  raw: string; // 原始 hash（不含 #），登入後導回用
}

/** 路由 → 路徑與需要的模組（null＝登入就能進；login 不需要登入） */
export const ROUTES: Record<RouteName, { path: string; module: ModuleId | null; label: string }> = {
  login: { path: "/login", module: null, label: "登入" },
  home: { path: "/home", module: null, label: "首頁" },
  wealth: { path: "/wealth", module: "wealth", label: "財管建議書" },
  credit: { path: "/credit", module: "credit", label: "授信報告" },
  compliance: { path: "/compliance", module: "compliance", label: "法遵檢核" },
  marketing: { path: "/marketing", module: "marketing", label: "行銷企劃" },
  research: { path: "/research", module: "research", label: "投研報告" },
  service_qa: { path: "/service-qa", module: "service_qa", label: "客服品質" },
  kb: { path: "/kb", module: "kb", label: "知識庫" },
  account: { path: "/account", module: "account", label: "個人帳戶" },
  admin_users: { path: "/admin/users", module: "admin", label: "帳號管理" },
  intake: { path: "/intake", module: "credit", label: "企業端收件" }, // 交接：企業端送件（RM、審查部、管理員）
  retail: { path: "/retail", module: "retail", label: "流程 R 個人銀行示範" },
};

export function parseHash(hash: string = window.location.hash): Route {
  const raw = hash.replace(/^#/, "") || "/";
  const [path, query = ""] = raw.split("?");
  const params: Record<string, string> = {};
  new URLSearchParams(query).forEach((v, k) => (params[k] = v));
  // F-210 入口頁停用（F-220）：#/ 或空 hash 落到 home（未登入 → 登入頁；已登入 → #/home）
  const name = (Object.keys(ROUTES) as RouteName[]).find((n) => ROUTES[n].path === path) ?? "home";
  return { name, params, raw };
}

/** 舊的客戶端 #/customer（含子路徑）已停用：企業端搬到官網 /#/business（F-220、F-228） */
export function isLegacyCustomer(raw: string): boolean {
  const path = raw.split("?")[0];
  return path === "/customer" || path.startsWith("/customer/");
}

export function href(name: RouteName, params: Record<string, string> = {}): string {
  const q = new URLSearchParams(params).toString();
  return `#${ROUTES[name].path}${q ? `?${q}` : ""}`;
}

export function navigate(name: RouteName, params: Record<string, string> = {}): void {
  window.location.hash = href(name, params);
}

/** 目前路由；hashchange 時更新 */
export function useRoute(): Route {
  const [route, setRoute] = useState<Route>(() => parseHash());
  useEffect(() => {
    const on = () => setRoute(parseHash());
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  return route;
}
