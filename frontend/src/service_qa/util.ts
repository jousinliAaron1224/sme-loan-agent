// 流程 F 小工具：時間格式、前端再遮罩一次（後端已遮罩；鐵律 27 的保險）。
import type { QaRisk } from "./types";

export const mmss = (s: number) => `${String(Math.floor(s / 60)).padStart(2, "0")}:${String(Math.floor(s % 60)).padStart(2, "0")}`;

/** 完整的 FAKE-ID-／FAKE-ACCT- 號碼只留末四碼（已經有 * 的不動） */
export function maskPii(text: string): string {
  return text.replace(/FAKE-(ID|ACCT)-([A-Za-z0-9]{5,})/g, (_m, kind: string, num: string) => `FAKE-${kind}-${"*".repeat(num.length - 4)}${num.slice(-4)}`);
}

export const RISK_CLASS: Record<QaRisk, string> = { 高: "sq-risk-high", 中: "sq-risk-mid", 低: "sq-risk-low" };

/** 網址 ?demo=1（hash 裡或 search 裡都算）→ 用 mock */
export function isDemo(params: Record<string, string>): boolean {
  if (params.demo === "1") return true;
  try {
    return new URLSearchParams(window.location.search).get("demo") === "1";
  } catch {
    return false;
  }
}
