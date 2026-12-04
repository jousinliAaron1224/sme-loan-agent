// 目前使用者與登入狀態（F-84、F-86）。介面約定：子代理只能「加」欄位，不能改名或刪除。
import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { api, getToken, setToken } from "../api";
import { device } from "./device";
import type { Me, ModuleId } from "./types";

export interface AuthValue {
  me: Me | null;
  /** 啟動時用既有 token 抓 /api/me 中 */
  loading: boolean;
  /** 被 401 踢回登入時的提示（「登入已過期，請重新登入。」），登入成功後清掉 */
  expiredMessage: string;
  login: (email: string, password: string, remember: boolean) => Promise<Me>;
  logout: () => void;
  refresh: () => Promise<void>;
  setMe: (me: Me) => void;
  can: (module: ModuleId) => boolean;
}

const AuthCtx = createContext<AuthValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [me, setMe] = useState<Me | null>(null);
  const [loading, setLoading] = useState(() => !!getToken());
  const [expiredMessage, setExpiredMessage] = useState("");

  const refresh = useCallback(async () => {
    if (!getToken()) {
      setMe(null);
      return;
    }
    try {
      setMe(await api.me());
    } catch {
      setMe(null);
    }
  }, []);

  useEffect(() => {
    refresh().finally(() => setLoading(false));
    const onExpired = () => {
      setMe(null);
      setExpiredMessage("登入已過期，請重新登入。");
    };
    window.addEventListener("auth:expired", onExpired);
    return () => window.removeEventListener("auth:expired", onExpired);
  }, [refresh]);

  const login = useCallback(async (email: string, password: string, remember: boolean) => {
    const res = await api.login(email, password, remember, device());
    setToken(res.token, remember);
    setMe(res.user);
    setExpiredMessage("");
    return res.user;
  }, []);

  const logout = useCallback(() => {
    setToken("");
    setMe(null);
    // F-323／F-324：清單收合狀態只在同一次登入內記住；登出就清掉，下一個人不會拿到上一個人的狀態
    try {
      Object.keys(window.sessionStorage)
        .filter((k) => k.startsWith("g-list-open:"))
        .forEach((k) => window.sessionStorage.removeItem(k));
    } catch {
      /* sessionStorage 不能用時略過 */
    }
  }, []);

  const value = useMemo<AuthValue>(
    () => ({ me, loading, expiredMessage, login, logout, refresh, setMe, can: (m) => !!me?.modules.includes(m) }),
    [me, loading, expiredMessage, login, logout, refresh],
  );
  return <AuthCtx.Provider value={value}>{children}</AuthCtx.Provider>;
}

export function useAuth(): AuthValue {
  const v = useContext(AuthCtx);
  if (!v) throw new Error("useAuth 要在 AuthProvider 裡面用");
  return v;
}
