// 介面約定（README 14.3、14.5）：子代理只能「加」欄位，不能改名或刪除。

export type Role = "advisor" | "wealth_supervisor" | "rm" | "credit_reviewer" | "admin" | "compliance_officer" | "compliance_head"
  | "marketing_planner" | "marketing_head" | "researcher" | "research_head" | "service_supervisor";
export type Perm = "admin" | "member";
export type ModuleId = "wealth" | "credit" | "compliance" | "marketing" | "research" | "service_qa" | "kb" | "account" | "admin" | "retail";

/** 名冊（GET /api/users）：不含 Email */
export interface UserBrief {
  user_id: string;
  name: string;
  role: Role;
  avatar_color: string;
}

/** 帳號（GET /api/me 的本體；任何 API 都不回 pw） */
export interface User extends UserBrief {
  email: string;
  contact_email: string;
  ext: string;
  title: string;
  perm: Perm;
  pw_changed_at: string | null;
  updated_at?: string;
}

export interface LoginRecord {
  ts: string;
  device: string;
}

/** GET /api/me */
export interface Me extends User {
  role_name: string;
  dept: string;
  modules: ModuleId[];
  view: "advisor" | "supervisor";
  logins: LoginRecord[];
}

/** POST /api/auth/login */
export interface LoginResult {
  token: string;
  expires_at: string;
  user: Me;
}

/** GET /api/admin/users 的一列 */
export interface AdminUserRow extends User {
  last_login: string | null;
  default_password: boolean;
}

export interface AuthAuditEntry {
  ts: string;
  actor: string;
  actor_name?: string;
  action: string;
  target: string;
  before?: unknown;
  after?: unknown;
}

/** 錯誤回應（HTTPException detail）：{detail: "中文訊息", code: "...", retry_after?} */
export interface ApiErrorBody {
  detail: string;
  code?: string;
  retry_after?: number;
}

export interface PosterBar {
  label: string;
  value: number;
  display: string;
}

export interface Poster {
  key: string;
  kind: string;
  title: string;
  desc: string;
  date: string;
  num: number;
  unit: string;
  cap: string;
  bars: PosterBar[];
  link: string;
}

export interface HomeTodo {
  title: string;
  sub: string;
  link: string;
}

export interface HomeNotice {
  doc_id: string;
  title: string;
  effective_date: string;
}

/** GET /api/home */
export interface HomeData {
  greeting_name: string;
  role: Role;
  posters: Poster[];
  todos: HomeTodo[];
  notices: HomeNotice[];
}

/** GET /api/home/search（F-93） */
export interface HomeSearchRow {
  id: string;
  doc_id: string;
  title: string;
  category: string;
  section: string;
  effective_date: string;
  snippet: string;
}

export interface HomeSearchResult {
  query: string;
  status: "ok" | "not_found";
  results: HomeSearchRow[];
}
