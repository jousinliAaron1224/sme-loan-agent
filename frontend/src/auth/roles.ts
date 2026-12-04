// 角色表（README 14.3.1，F-85）：只給畫面顯示用（名稱、部門、顏色）。
// 正本在後端 backend/app/auth/roles.py；能進哪些模組一律看 GET /api/me 的 modules，前端不自己猜。
import type { ModuleId, Perm, Role } from "./types";

export interface RoleInfo {
  name: string;
  dept: string;
  /** 示範帳號膠囊上的短名稱 */
  short: string;
  /** 角色標籤顏色（顯示用） */
  color: string;
}

export const ROLES: Record<Role, RoleInfo> = {
  advisor: { name: "理專", dept: "財富管理部", short: "理專", color: "#2F5D8A" },
  wealth_supervisor: { name: "財管主管", dept: "財富管理部", short: "財管主管", color: "#3F6B4E" },
  rm: { name: "企金 RM", dept: "企業金融部", short: "企金RM", color: "#6B4E9B" },
  credit_reviewer: { name: "審查部", dept: "授信審查部", short: "審查部", color: "#8A1C1C" },
  admin: { name: "系統管理員", dept: "資訊處", short: "管理員", color: "#4A4A4A" },
  compliance_officer: { name: "法遵專員", dept: "法令遵循處", short: "法遵專員", color: "#6B4E9B" },
  compliance_head: { name: "法遵主管", dept: "法令遵循處", short: "法遵主管", color: "#8A1C1C" },
  marketing_planner: { name: "行銷企劃", dept: "行銷企劃部", short: "行銷企劃", color: "#C8161D" },
  marketing_head: { name: "行銷主管", dept: "行銷企劃部", short: "行銷主管", color: "#8A1C1C" },
  researcher: { name: "投資研究員", dept: "財富管理部投資研究科", short: "研究員", color: "#2F5D8A" },
  research_head: { name: "研究主管", dept: "財富管理部投資研究科", short: "研究主管", color: "#3F6B4E" },
  service_supervisor: { name: "客服主管", dept: "客服中心", short: "客服主管", color: "#6B4E9B" },
};

/** 下拉與列表的固定順序 */
export const ROLE_ORDER: Role[] = ["advisor", "wealth_supervisor", "rm", "credit_reviewer", "compliance_officer", "compliance_head", "marketing_planner", "marketing_head", "researcher", "research_head", "service_supervisor", "admin"];

export const PERM_NAME: Record<Perm, string> = { admin: "管理員", member: "一般" };
export const PERM_ORDER: Perm[] = ["admin", "member"];

/** 模組中文名（「需要〇〇角色」提示與選單用） */
export const MODULE_NAME: Record<ModuleId, string> = {
  wealth: "財管建議書",
  credit: "授信報告",
  compliance: "法遵檢核",
  marketing: "行銷企劃",
  research: "投研報告",
  service_qa: "客服品質",
  kb: "知識庫",
  account: "個人帳戶",
  admin: "帳號管理",
  retail: "流程 R 個人銀行示範",
};

/** 示範帳號（README 14.3.2，工程預設）：登入頁的 5 個膠囊 */
export const DEMO_PASSWORD = "huanan2026";
export const DEMO_ACCOUNTS: { role: Role; email: string }[] = [
  { role: "advisor", email: "advisor@workbench.demo" },
  { role: "wealth_supervisor", email: "supervisor@workbench.demo" },
  { role: "rm", email: "rm@workbench.demo" },
  { role: "credit_reviewer", email: "reviewer@workbench.demo" },
  { role: "compliance_officer", email: "compliance@workbench.demo" },
  { role: "compliance_head", email: "compliance-head@workbench.demo" },
  { role: "marketing_planner", email: "marketing@workbench.demo" },
  { role: "marketing_head", email: "marketing-head@workbench.demo" },
  { role: "researcher", email: "research@workbench.demo" },
  { role: "research_head", email: "research-head@workbench.demo" },
  { role: "service_supervisor", email: "service-qa@workbench.demo" },
  { role: "admin", email: "admin@workbench.demo" },
];

/** 頭像底色 6 選 1（README 14.3.3，工程預設） */
export const AVATAR_COLORS = ["#C8161D", "#8A1C1C", "#2F5D8A", "#3F6B4E", "#6B4E9B", "#4A4A4A"];

export function roleName(role: string): string {
  return ROLES[role as Role]?.name ?? role;
}

export function roleDept(role: string): string {
  return ROLES[role as Role]?.dept ?? "";
}
