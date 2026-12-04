import type { Confirm } from "./types";

export class NeedConfirm extends Error {
  constructor(public payload: Confirm) { super(payload.title); }
}

export async function call<T>(path: string, body?: unknown): Promise<T> {
  let r: Response;
  try {
    r = await fetch(`/api${path}`, body === undefined ? {} : {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
    });
  } catch {
    throw new Error("系統連線失敗，請重新操作");
  }
  const data = await r.json().catch(() => ({}));
  if (r.status === 409 && data.confirm) throw new NeedConfirm(data.confirm);
  if (!r.ok) throw new Error(data.error || "處理失敗，請重新操作");
  return data as T;
}
