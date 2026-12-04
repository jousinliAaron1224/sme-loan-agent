import type {
  AgentEvent,
  CloudStatus,
  CustomerDetail,
  CustomerSummary,
  Health,
  KBDocDetail,
  KBDocSummary,
  AuditEntry,
  CreditCase,
  CreditQueueRow,
  ReviewQuestion,
  Proposal,
  ReviewRow,
  UploadInfo,
  ComplianceResult,
  WealthClient,
  Workflow,
} from "./types";
import type { Notice, RegUpdate, ReviewCase, VersionDiff } from "./compliance/types";
import type { AdminUserRow, AuthAuditEntry, HomeData, HomeSearchResult, LoginRecord, LoginResult, Me, User, UserBrief } from "./auth/types";

// ---- F-84：token（記住我＝localStorage，否則 sessionStorage；不用 cookie）----
export const TOKEN_KEY = "workbench.token";

export function getToken(): string {
  return localStorage.getItem(TOKEN_KEY) ?? sessionStorage.getItem(TOKEN_KEY) ?? "";
}

export function setToken(token: string, remember = false): void {
  localStorage.removeItem(TOKEN_KEY);
  sessionStorage.removeItem(TOKEN_KEY);
  if (token) (remember ? localStorage : sessionStorage).setItem(TOKEN_KEY, token);
}

/** <audio>/<img> 這種不能帶標頭的網址：加 ?access_token=（後端只對 GET /api/uploads/{id} 接受） */
export function withToken(url: string): string {
  const t = getToken();
  return t ? `${url}${url.includes("?") ? "&" : "?"}access_token=${encodeURIComponent(t)}` : url;
}

/** API 錯誤：message＝後端 detail（中文），另帶 status、code、retry_after */
export class ApiError extends Error {
  constructor(message: string, public status: number, public code?: string, public retryAfter?: number) {
    super(message);
  }
}

/** 所有 /api 呼叫都走這裡：自動帶 Authorization；401 時清 token 並發出 auth:expired（登入 API 本身除外） */
export async function authFetch(url: string, init: RequestInit = {}): Promise<Response> {
  const headers = new Headers(init.headers);
  const token = getToken();
  if (token && !headers.has("Authorization")) headers.set("Authorization", `Bearer ${token}`);
  const res = await fetch(url, { ...init, headers });
  if (res.status === 401 && !url.startsWith("/api/auth/login")) {
    setToken("");
    window.dispatchEvent(new Event("auth:expired"));
  }
  return res;
}

async function json<T>(res: Response): Promise<T> {
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    const d = body.detail;
    // 新 API 的 detail 可能是 {detail, code, retry_after} 物件或字串
    if (d && typeof d === "object") throw new ApiError(d.detail ?? `HTTP ${res.status}`, res.status, d.code, d.retry_after);
    throw new ApiError(d ?? `HTTP ${res.status}`, res.status, body.code, body.retry_after);
  }
  return res.json() as Promise<T>;
}

export const api = {
  health: () => authFetch("/api/health").then((r) => json<Health>(r)),
  customers: () => authFetch("/api/customers").then((r) => json<CustomerSummary[]>(r)),
  customer: (id: string) => authFetch(`/api/customers/${id}`).then((r) => json<CustomerDetail>(r)),
  createSession: (customer_id: string, workflow_id?: string) =>
    authFetch("/api/sessions", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ customer_id, workflow_id }),
    }).then((r) => json<{ session_id: string; workflow_id: string }>(r)),
  workflows: () => authFetch("/api/workflows").then((r) => json<Workflow[]>(r)),
  wealthClients: () => authFetch("/api/wealth/clients").then((r) => json<WealthClient[]>(r)),
  creditCases: () => authFetch("/api/credit/cases").then((r) => json<CreditCase[]>(r)),
  creditAnswer: (reportId: string, questionId: string, answer: string) =>
    authFetch(`/api/credit/reports/${encodeURIComponent(reportId)}/review/${encodeURIComponent(questionId)}/answer`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ answer }),
    }).then((r) => json<{ question: ReviewQuestion; compliance: ComplianceResult | null; proposal: Proposal }>(r)),
  creditQueue: () => authFetch("/api/credit/queue").then((r) => json<CreditQueueRow[]>(r)),
  creditReport: (reportId: string) => authFetch(`/api/credit/reports/${encodeURIComponent(reportId)}`).then((r) => json<Proposal>(r)),
  creditDecision: (reportId: string, decision: "approve" | "conditional" | "return", comment: string, conditions: string[]) =>
    authFetch(`/api/credit/reports/${encodeURIComponent(reportId)}/decision`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ decision, comment, conditions }),
    }).then((r) => json<{ proposal: Proposal; audit: AuditEntry[] }>(r)),
  creditAudit: (reportId: string) => authFetch(`/api/credit/reports/${encodeURIComponent(reportId)}/audit`).then((r) => json<AuditEntry[]>(r)),
  patchSection: (proposalId: string, sectionId: string, text: string, kind?: string) =>
    authFetch(`${kind === "credit" ? "/api/credit/reports/" : "/api/proposals/"}${encodeURIComponent(proposalId)}/sections/${encodeURIComponent(sectionId)}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text }),
    }).then((r) =>
      json<{ section: { status: string; problems: { message: string }[] }; compliance: ComplianceResult | null; proposal: Proposal }>(r),
    ),
  proposal: (proposalId: string) => authFetch(`/api/proposals/${encodeURIComponent(proposalId)}`).then((r) => json<Proposal>(r)),
  reviewQueue: () => authFetch("/api/review/queue").then((r) => json<ReviewRow[]>(r)),
  review: (proposalId: string, decision: "approve" | "return", comment: string) =>
    authFetch(`/api/proposals/${encodeURIComponent(proposalId)}/review`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ decision, comment }),
    }).then((r) => json<{ proposal: Proposal; audit: AuditEntry[] }>(r)),
  audit: (proposalId: string) => authFetch(`/api/proposals/${encodeURIComponent(proposalId)}/audit`).then((r) => json<AuditEntry[]>(r)),
  cloudStatus: () => authFetch("/api/cloud/status").then((r) => json<CloudStatus>(r)),
  cloudRefresh: () => authFetch("/api/cloud/status/refresh", { method: "POST" }).then((r) => json<CloudStatus>(r)),
  upload: (file: File, sessionId: string) => {
    const form = new FormData();
    form.append("file", file);
    form.append("session_id", sessionId);
    return authFetch("/api/uploads", { method: "POST", body: form }).then((r) => json<UploadInfo>(r));
  },
  kbDocs: () => authFetch("/api/kb/docs").then((r) => json<KBDocSummary[]>(r)),
  kbDoc: (docId: string) => authFetch(`/api/kb/docs/${encodeURIComponent(docId)}`).then((r) => json<KBDocDetail>(r)),
  reset: () => authFetch("/api/reset", { method: "POST" }).then((r) => json<{ status: string }>(r)),

  // ---- 帳號與首頁（F-82～F-89，README 14.3.5）----
  login: (email: string, password: string, remember: boolean, device: string) =>
    authFetch("/api/auth/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ email, password, remember, device }),
    }).then((r) => json<LoginResult>(r)),
  me: () => authFetch("/api/me").then((r) => json<Me>(r)),
  patchMe: (patch: Partial<Pick<User, "name" | "contact_email" | "ext" | "title" | "avatar_color">>) =>
    authFetch("/api/me", {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(patch),
    }).then((r) => json<Me>(r)),
  changePassword: (current_password: string, new_password: string) =>
    authFetch("/api/me/password", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ current_password, new_password }),
    }).then((r) => json<{ ok: boolean }>(r)),
  myLogins: () => authFetch("/api/me/logins").then((r) => json<LoginRecord[]>(r)),
  users: () => authFetch("/api/users").then((r) => json<UserBrief[]>(r)),
  adminUsers: () => authFetch("/api/admin/users").then((r) => json<AdminUserRow[]>(r)),
  adminPatchUser: (userId: string, patch: Partial<Pick<User, "name" | "role" | "perm">>) =>
    authFetch(`/api/admin/users/${encodeURIComponent(userId)}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(patch),
    }).then((r) => json<AdminUserRow>(r)),
  adminResetPassword: (userId: string) =>
    authFetch(`/api/admin/users/${encodeURIComponent(userId)}/reset-password`, { method: "POST" }).then((r) => json<AdminUserRow>(r)),
  adminAudit: () => authFetch("/api/admin/audit").then((r) => json<AuthAuditEntry[]>(r)),
  home: () => authFetch("/api/home").then((r) => json<HomeData>(r)),
  // ---- 流程 C 法遵檢核（README 15.8.2）；「AI 初審」「分析衝擊」用 streamEvents(url, {}, onEvent) ----
  cpCases: () => authFetch("/api/compliance/reviews").then((r) => json<ReviewCase[]>(r)),
  cpCase: (caseId: string) => authFetch(`/api/compliance/reviews/${encodeURIComponent(caseId)}`).then((r) => json<ReviewCase>(r)),
  cpCreate: (body: { title: string; submitter_dept: string; purpose: string; doc_type?: string; file_id?: string; text?: string }) =>
    authFetch("/api/compliance/reviews", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }).then((r) =>
      json<ReviewCase>(r),
    ),
  cpRunUrl: (caseId: string) => `/api/compliance/reviews/${encodeURIComponent(caseId)}/run`,
  cpDecide: (caseId: string, findingId: string, body: { decision: "accept" | "edit" | "reject" | "pending"; text?: string; reason?: string }) =>
    authFetch(`/api/compliance/reviews/${encodeURIComponent(caseId)}/findings/${encodeURIComponent(findingId)}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }).then((r) => json<ReviewCase>(r)),
  cpRevise: (caseId: string) =>
    authFetch(`/api/compliance/reviews/${encodeURIComponent(caseId)}/revise`, { method: "POST" }).then((r) => json<ReviewCase>(r)),
  /** 選結論、寫意見後送主管核決：回 NDJSON（確認卡 submit_opinion），用 streamEvents */
  cpSubmitUrl: (caseId: string) => `/api/compliance/reviews/${encodeURIComponent(caseId)}/submit`,
  cpDiff: (caseId: string, from: number, to: number) =>
    authFetch(`/api/compliance/reviews/${encodeURIComponent(caseId)}/diff?from=${from}&to=${to}`).then((r) => json<VersionDiff>(r)),
  cpRegs: () => authFetch("/api/compliance/reg-updates").then((r) => json<RegUpdate[]>(r)),
  cpReg: (regId: string) => authFetch(`/api/compliance/reg-updates/${encodeURIComponent(regId)}`).then((r) => json<RegUpdate>(r)),
  cpAddReg: (body: { source: string; title: string; full_text?: string; file_id?: string; date?: string }) =>
    authFetch("/api/compliance/reg-updates", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }).then((r) =>
      json<RegUpdate>(r),
    ),
  cpRegRunUrl: (regId: string) => `/api/compliance/reg-updates/${encodeURIComponent(regId)}/run`,
  cpPatchObligation: (regId: string, obId: string, body: { coverage?: string; owner_dept?: string; amendment?: Record<string, string> }) =>
    authFetch(`/api/compliance/reg-updates/${encodeURIComponent(regId)}/obligations/${encodeURIComponent(obId)}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }).then((r) => json<RegUpdate>(r)),
  /** 產生通報單：回 NDJSON（確認卡 create_notice），用 streamEvents */
  cpNoticeUrl: (regId: string) => `/api/compliance/reg-updates/${encodeURIComponent(regId)}/notice`,
  cpNotices: () => authFetch("/api/compliance/notices").then((r) => json<Notice[]>(r)),
  /** 「問 AI」抽屜：跟 /api/chat 一樣，session_id 用案件的 session（沒有就先 run） */
  homeSearch: (q: string) => authFetch(`/api/home/search?q=${encodeURIComponent(q)}`).then((r) => json<HomeSearchResult>(r)),
};

/** POST 之後逐行讀 NDJSON 事件，每讀到一個就呼叫 onEvent（步驟面板即時更新）。 */
export async function streamEvents(url: string, body: unknown, onEvent: (e: AgentEvent) => void): Promise<void> {
  const res = await authFetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!res.ok || !res.body) {
    const detail = await res.json().catch(() => ({}));
    throw new Error(detail.detail ?? `HTTP ${res.status}`);
  }
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    let nl: number;
    while ((nl = buffer.indexOf("\n")) >= 0) {
      const line = buffer.slice(0, nl).trim();
      buffer = buffer.slice(nl + 1);
      if (line) onEvent(JSON.parse(line) as AgentEvent);
    }
  }
  if (buffer.trim()) onEvent(JSON.parse(buffer) as AgentEvent);
}
