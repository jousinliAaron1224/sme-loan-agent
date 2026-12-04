// 路由＋外框（README 14.1）：沒登入 → 登入頁；已登入 → AppShell 包各頁。
// 工作台（#/wealth、#/credit、#/retail）進過之後保持掛載、只用 hidden 藏起來：從知識庫按上一頁回來，對話與 session 都在。
import { useEffect, useState } from "react";
import { AccountPage } from "./auth/AccountPage";
import { AdminUsersPage } from "./auth/AdminUsersPage";
import { useAuth } from "./auth/AuthContext";
import { LoginPage } from "./auth/LoginPage";
import type { Me } from "./auth/types";
import { href, navigate, ROUTES, useRoute, type Route, type RouteName } from "./router";
import { AppShell } from "./shell/AppShell";
import { CompliancePage } from "./compliance/CompliancePage";
import { MarketingPage } from "./marketing/MarketingPage";
import { ResearchPage } from "./research/ResearchPage";
import { ServiceQaPage } from "./service_qa/ServiceQaPage";
import { CustomerRoute } from "./shell/CustomerRoute";
import { EntryPage } from "./shell/EntryPage";
import { HomePage } from "./shell/HomePage";
import { KbPage } from "./shell/KbPage";
import { needRoleText } from "./shell/nav";
import "./shell/shell.css";
import WorkbenchPage, { type ViewRole, type WorkflowId } from "./WorkbenchPage";

type WbRoute = "wealth" | "credit" | "retail";
const WORKBENCHES: { route: WbRoute; workflowId: WorkflowId; param: string }[] = [
  { route: "wealth", workflowId: "wealth_proposal", param: "customer" },
  { route: "credit", workflowId: "credit_memo", param: "case" },
  { route: "retail", workflowId: "retail_demo", param: "customer" },
];
/** 外框＝一個畫面高、裡面各區自己捲動的頁 */
/** 流程 C～F 的模組頁：進過就一直掛著（切頁不丟進度） */
type ModPage = "compliance" | "marketing" | "research" | "service_qa";
const MOD_PAGES: ModPage[] = ["compliance", "marketing", "research", "service_qa"];
const FILL: RouteName[] = ["wealth", "credit", "compliance", "marketing", "research", "service_qa", "retail", "kb"];

/** 登入後要回去的頁（只接受站內路徑，不回登入頁） */
function safeNext(next: string | undefined): string {
  return next && next.startsWith("/") && !next.startsWith("/login") ? next : ROUTES.home.path;
}

export default function App() {
  const { me, loading } = useAuth();
  const route = useRoute();

  useEffect(() => {
    if (loading) return;
    if (route.name === "customer") return; // 客戶端不用行員登入
    if (route.name === "entry") {
      if (me) window.location.replace(href("home")); // 已登入的行員打開網站仍到首頁
      return;
    }
    if (!me) {
      // 沒登入打任何路由 → 登入頁，登入後回到原本要去的頁
      if (route.name !== "login") window.location.replace(href("login", route.raw === ROUTES.home.path ? {} : { next: route.raw }));
      return;
    }
    // 已登入還在登入頁 → ?next= 指的頁或首頁
    if (route.name === "login") window.location.replace(`#${safeNext(route.params.next)}`);
  }, [me, loading, route]);

  if (route.name === "customer") return <CustomerRoute />; // F-213：客戶端（組員程式，partner/）
  if (loading) return <div className="shell-loading">載入中…</div>;
  if (route.name === "entry" && !me) return <EntryPage />; // F-210 入口頁
  if (!me) return <LoginPage />;
  // 換人登入 → 整個工作區重建（工作台的對話、session 不帶到下一個人）
  return <Workspace key={me.user_id} me={me} route={route} />;
}

function Workspace({ me, route }: { me: Me; route: Route }) {
  const [visited, setVisited] = useState<Partial<Record<WbRoute | ModPage, boolean>>>({});
  const [flash, setFlash] = useState("");
  const [adminView, setAdminView] = useState<{ wealth: ViewRole; credit: ViewRole }>({ wealth: "advisor", credit: "advisor" });

  const isAdmin = me.role === "admin";
  const module = ROUTES[route.name].module;
  const known = route.raw.split("?")[0] === ROUTES[route.name].path;
  const allowed = !module || me.modules.includes(module);
  // 實際顯示的頁：登入頁（正在轉走）、不存在、沒權限 → 首頁
  const page: RouteName = route.name === "login" || !known || !allowed ? "home" : route.name;

  useEffect(() => {
    if (route.name === "login") return;
    if (!known) {
      window.location.replace(href("home")); // 不存在的路由 → 首頁
    } else if (!allowed && module) {
      setFlash(needRoleText(module)); // 沒權限 → 回首頁並提示
      window.location.replace(href("home"));
    }
  }, [route.raw, route.name, known, allowed, module]);

  useEffect(() => {
    if (page === "wealth" || page === "credit" || page === "retail" || MOD_PAGES.includes(page as ModPage)) setVisited((v) => (v[page as WbRoute | ModPage] ? v : { ...v, [page]: true }));
  }, [page]);

  // 管理員：網址的 ?view=supervisor（首頁海報「待覆核」「待審案件」的連結）預設「檢視身分」；一般帳號照 me.view
  const viewParam = route.params.view;
  useEffect(() => {
    if (!isAdmin || (page !== "wealth" && page !== "credit")) return;
    if (viewParam === "advisor" || viewParam === "supervisor") setAdminView((v) => (v[page] === viewParam ? v : { ...v, [page]: viewParam }));
  }, [isAdmin, page, viewParam]);

  useEffect(() => {
    if (!flash) return;
    const t = window.setTimeout(() => setFlash(""), 8000);
    return () => window.clearTimeout(t);
  }, [flash]);

  const viewFor = (r: WbRoute): ViewRole => (r === "retail" ? "advisor" : isAdmin ? adminView[r] : me.view);

  return (
    <AppShell route={{ ...route, name: page }} fill={FILL.includes(page)} flash={flash} onCloseFlash={() => setFlash("")}>
      {page === "home" && <HomePage />}
      {page === "kb" && <KbPage params={route.params} />}
      {page === "account" && <AccountPage />}
      {page === "admin_users" && <AdminUsersPage />}
      {MOD_PAGES.map((m) => {
        if (!visited[m] && page !== m) return null;
        const props = { params: page === m ? route.params : {}, view: (isAdmin ? "admin" : me.view) as "advisor" | "supervisor" | "admin" };
        return (
          <div key={m} className="shell-page" hidden={page !== m}>
            {m === "compliance" && <CompliancePage {...props} />}
            {m === "marketing" && <MarketingPage {...props} />}
            {m === "research" && <ResearchPage {...props} />}
            {m === "service_qa" && <ServiceQaPage {...props} />}
          </div>
        );
      })}
      {WORKBENCHES.map((w) =>
        visited[w.route] || page === w.route ? (
          <div key={w.route} className="shell-page" hidden={page !== w.route}>
            <WorkbenchPage
              workflowId={w.workflowId}
              role={viewFor(w.route)}
              onRoleChange={isAdmin && w.route !== "retail" ? (r) => setAdminView((v) => ({ ...v, [w.route]: r })) : undefined}
              initialCustomer={page === w.route ? route.params[w.param] : undefined}
              onOpenKb={me.modules.includes("kb") ? (docId, hl) => navigate("kb", { doc: docId, ...(hl ? { hl } : {}), from: w.route }) : undefined}
            />
          </div>
        ) : null,
      )}
    </AppShell>
  );
}
