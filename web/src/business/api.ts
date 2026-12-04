// 照抄自組員客戶端 repo（AI 金融夥伴）frontend/src/api.ts，來源 commit 7b59d45；改動見 web/src/business/CustomerApp.tsx 檔頭。
import type { Confirm } from "./types";

export class NeedConfirm extends Error {
  constructor(public payload: Confirm) { super(payload.title); }
}

/** 後端掛在 /api/partner（不需行員 token，所以用一般 fetch，不用本 repo 的 authFetch）。 */
export const API_BASE = "/api/partner";
export const PERSONAL_LOAN_PATH = "/personal-loan";
/** 原始憑證圖檔（組員原本是靜態掛載 /sources/<檔名>）。 */
export const SOURCE_IMG_BASE = "/api/partner/source-images/";

export async function call<T>(path: string, body?: unknown): Promise<T> {
  let r: Response;
  try {
    r = await fetch(`${API_BASE}${path}`, body === undefined ? {} : {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
    });
  } catch {
    throw new Error("系統連線失敗，請重新操作");
  }
  const data = await r.json().catch(() => ({}));
  if (r.status === 409 && data.confirm) throw new NeedConfirm(data.confirm);
  if (!r.ok) throw new Error(data.error || (typeof data.detail === "string" && data.detail) || "處理失敗，請重新操作");
  return data as T;
}
