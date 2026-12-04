// 帳號欄位與密碼規則（README 14.3.4；照法巴版 auth.js 的 PW_RULES、strength、updateProfile、changePassword 逐行改寫）。
// 前端即時提示，後端會再檢查一次；後端的錯誤訊息直接顯示。
import { AVATAR_COLORS } from "./roles";

export const PW_RULES: { id: "len" | "mix"; label: string; ok: (pw: string) => boolean }[] = [
  { id: "len", label: "至少 8 個字", ok: (pw) => pw.length >= 8 },
  { id: "mix", label: "包含英文和數字", ok: (pw) => /[A-Za-z]/.test(pw) && /\d/.test(pw) },
];

/** 1 弱、2 中、3 強（0＝沒輸入） */
export function strength(pw: string): 0 | 1 | 2 | 3 {
  if (!pw) return 0;
  let s = 0;
  if (pw.length >= 8) s++;
  if (pw.length >= 12) s++;
  if (/[a-z]/.test(pw) && /[A-Z]/.test(pw)) s++;
  if (/\d/.test(pw)) s++;
  if (/[^A-Za-z0-9]/.test(pw)) s++;
  return s <= 2 ? 1 : s === 3 ? 2 : 3;
}
export const STRENGTH_NAME = ["", "弱", "中等", "強"];

/** 改密碼前的檢查；回傳錯誤訊息或 null（目前密碼對不對由後端驗） */
export function checkNewPassword(oldPw: string, newPw: string, confirm: string): string | null {
  if (!oldPw) return "請輸入目前密碼。";
  const bad = PW_RULES.find((r) => !r.ok(newPw));
  if (bad) return `新密碼需要${bad.label}。`;
  if (newPw === oldPw) return "新密碼不能和目前密碼相同。";
  if (newPw !== confirm) return "兩次輸入的新密碼不一樣。";
  return null;
}

export interface ProfileInput {
  name: string;
  title: string;
  contact_email: string;
  ext: string;
  avatar_color: string;
}

/** 個人資料檢查；回傳錯誤訊息或 null（訊息同後端） */
export function checkProfile(p: ProfileInput): string | null {
  const name = p.name.trim();
  const email = p.contact_email.trim();
  const ext = p.ext.trim();
  const title = p.title.trim();
  if (!name) return "請輸入姓名。";
  if (name.length > 20) return "姓名最多 20 個字。";
  if (email && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) return "Email 格式不正確。";
  if (ext && !/^\d{1,6}$/.test(ext)) return "分機只能是 1–6 位數字。";
  if (title.length > 30) return "職稱最多 30 個字。";
  if (!AVATAR_COLORS.includes(p.avatar_color)) return "請選擇頭像顏色。";
  return null;
}

/** 2026/12/04 10:23 */
export function fmtDateTime(ts: string | null | undefined): string {
  if (!ts) return "";
  const d = new Date(ts);
  if (Number.isNaN(d.getTime())) return ts;
  const p = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}/${p(d.getMonth() + 1)}/${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`;
}

/** 頭像上的字：姓名第一個字 */
export function initial(name: string | undefined): string {
  return (name ?? "").trim().slice(0, 1) || "?";
}

/** 錯誤轉成畫面上的訊息（ApiError.message 就是後端的中文 detail） */
export function errMessage(e: unknown): string {
  if (e instanceof TypeError) return "連線失敗，請檢查網路後再試。";
  if (e instanceof Error && e.message) return e.message;
  return "伺服器暫時無法處理，請稍後再試。";
}
