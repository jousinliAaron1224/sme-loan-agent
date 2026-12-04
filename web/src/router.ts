// 官網 hash 路由（F-221，不加 react-router）：#/、#/personal、#/business（子頁 #/business/...）、#/other（AI 小幫手，F-261）。
// 舊網址轉址（F-228）：後台的 hash → /staff/ 加同一個 hash；#/customer… → #/business…。
import { useEffect, useState } from "react";

export type RouteName = "home" | "personal" | "business" | "other";

export interface Route {
  name: RouteName;
  path: string; // 不含 # 與 ?query
  params: Record<string, string>;
}

/** 後台（/staff/）的路由前綴：hash 是這些（或其子路徑）就轉到後台 */
const STAFF_PATHS = [
  "/login", "/home", "/wealth", "/credit", "/compliance", "/marketing",
  "/research", "/service-qa", "/kb", "/account", "/admin", "/retail",
];

const under = (path: string, base: string) => path === base || path.startsWith(base + "/");

/** 回傳要轉去的完整網址或新 hash；不用轉時回 null */
export function legacyTarget(hash: string = window.location.hash): { staff: string } | { hash: string } | null {
  const raw = hash.replace(/^#/, "");
  if (!raw) return null;
  const path = raw.split("?")[0];
  if (STAFF_PATHS.some((p) => under(path, p))) return { staff: "/staff/#" + raw };
  if (under(path, "/customer")) return { hash: "#/business" + raw.slice("/customer".length) };
  return null;
}

/** 有舊網址就轉；回傳 true 表示已經轉去後台（整頁換掉，不用再渲染） */
export function applyLegacyRedirect(): boolean {
  const t = legacyTarget();
  if (!t) return false;
  if ("staff" in t) {
    window.location.replace(t.staff);
    return true;
  }
  window.location.replace(t.hash);
  return false;
}

export function parseHash(hash: string = window.location.hash): Route {
  const raw = hash.replace(/^#/, "") || "/";
  const [path, query = ""] = raw.split("?");
  const params: Record<string, string> = {};
  new URLSearchParams(query).forEach((v, k) => (params[k] = v));
  const name: RouteName = under(path, "/business")
    ? "business"
    : under(path, "/personal")
      ? "personal"
      : under(path, "/other")
        ? "other"
        : "home";
  return { name, path, params };
}

export function useRoute(): Route {
  const [route, setRoute] = useState<Route>(() => parseHash());
  useEffect(() => {
    const onChange = () => {
      if (applyLegacyRedirect()) return;
      setRoute(parseHash());
    };
    window.addEventListener("hashchange", onChange);
    return () => window.removeEventListener("hashchange", onChange);
  }, []);
  return route;
}
