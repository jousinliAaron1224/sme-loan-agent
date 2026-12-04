// 外框共用：模組需要哪個角色（提示文字用）、跳到後端給的連結
import type { ModuleId } from "../auth/types";

/** 「這個功能需要「〇〇」角色」的〇〇（角色名稱照 backend/app/auth/roles.py 的 ROLES） */
export const MODULE_NEED: Record<ModuleId, string> = {
  wealth: "理專或財管主管",
  credit: "企金 RM 或審查部",
  compliance: "法遵專員或法遵主管",
  marketing: "行銷企劃或行銷主管",
  research: "投資研究員或研究主管",
  service_qa: "客服主管",
  kb: "行員",
  account: "行員",
  admin: "系統管理員",
  retail: "系統管理員",
};

export const needRoleText = (m: ModuleId) => `這個功能需要「${MODULE_NEED[m]}」角色`;

/** 後端給的連結（`#/wealth?customer=W003`、`/wealth?...`、`wealth?...` 都接受）→ 換 hash */
export function goLink(link: string): void {
  if (!link) return;
  const h = link.startsWith("#") ? link : link.startsWith("/") ? `#${link}` : `#/${link}`;
  window.location.hash = h;
}
