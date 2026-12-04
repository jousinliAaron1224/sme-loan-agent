// AI 小幫手的公開 API（8.4）：/api/public/guide/*，不用登入、不帶 token（鐵律 30）。
// 網址有 ?demo=1（放在 ? 或 hash 的 ? 都可以）就改用 mock.ts，不打後端；同一個分頁之後都記得。
import * as mock from "./mock";
import {
  GUIDE_HANDOFF_KEY,
  type CatalogResponse,
  type ChatRequest,
  type FeatureEntry,
  type GuideEvent,
  type GuideHandoff,
  type HandoffRequest,
  type HandoffResponse,
} from "./types";

const BASE = "/api/public/guide";
const DEMO_KEY = "guide_demo";

export function isDemo(): boolean {
  const hashQuery = window.location.hash.split("?")[1] ?? "";
  const on =
    new URLSearchParams(window.location.search).get("demo") === "1" || new URLSearchParams(hashQuery).get("demo") === "1";
  try {
    if (on) sessionStorage.setItem(DEMO_KEY, "1");
    return on || sessionStorage.getItem(DEMO_KEY) === "1";
  } catch {
    return on;
  }
}

/** UUID（http 下沒有 crypto.randomUUID，用 getRandomValues 自己拼） */
export function newConversationId(): string {
  if (typeof crypto.randomUUID === "function" && window.isSecureContext) return crypto.randomUUID();
  const b = crypto.getRandomValues(new Uint8Array(16));
  b[6] = (b[6] & 0x0f) | 0x40;
  b[8] = (b[8] & 0x3f) | 0x80;
  const h = [...b].map((x) => x.toString(16).padStart(2, "0")).join("");
  return `${h.slice(0, 8)}-${h.slice(8, 12)}-${h.slice(12, 16)}-${h.slice(16, 20)}-${h.slice(20)}`;
}

async function errorText(r: Response): Promise<string> {
  const d = await r.json().catch(() => ({}));
  if (typeof d.detail === "string") return d.detail;
  if (typeof d.message === "string") return d.message;
  if (typeof d.error === "string") return d.error;
  if (r.status === 429) return "訊息太多了，請稍後再試";
  return "小幫手暫時連不上，請稍後再試";
}

export async function fetchCatalog(): Promise<FeatureEntry[]> {
  if (isDemo()) return mock.catalog();
  const r = await fetch(`${BASE}/catalog`);
  if (!r.ok) throw new Error(await errorText(r));
  const d = (await r.json()) as CatalogResponse;
  return Array.isArray(d) ? d : d.features;
}

/** POST /chat 之後逐行讀 NDJSON，每讀到一個事件就呼叫 onEvent */
export async function streamChat(body: ChatRequest, onEvent: (e: GuideEvent) => void, signal?: AbortSignal): Promise<void> {
  if (isDemo()) return mock.chat(body, onEvent, signal);
  let r: Response;
  try {
    r = await fetch(`${BASE}/chat`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
      signal,
    });
  } catch (e) {
    if ((e as Error).name === "AbortError") return;
    throw new Error("小幫手暫時連不上，請稍後再試");
  }
  if (!r.ok || !r.body) throw new Error(await errorText(r));
  const reader = r.body.getReader();
  const decoder = new TextDecoder();
  let buf = "";
  const flush = (line: string) => {
    const t = line.trim();
    if (!t) return;
    try {
      onEvent(JSON.parse(t) as GuideEvent);
    } catch {
      /* 壞掉的一行就跳過 */
    }
  };
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    buf += decoder.decode(value, { stream: true });
    let nl: number;
    while ((nl = buf.indexOf("\n")) >= 0) {
      flush(buf.slice(0, nl));
      buf = buf.slice(nl + 1);
    }
  }
  flush(buf);
}

export async function resetConversation(conversation_id: string): Promise<void> {
  if (isDemo()) return mock.reset(conversation_id);
  await fetch(`${BASE}/reset`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ conversation_id }),
  }).catch(() => undefined); // 清不掉也沒關係，前端換新的 conversation_id
}

export async function createHandoff(body: HandoffRequest): Promise<HandoffResponse> {
  if (isDemo()) return mock.handoff(body);
  let r: Response;
  try {
    r = await fetch(`${BASE}/handoffs`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
  } catch {
    throw new Error("送出失敗，請稍後再試");
  }
  if (!r.ok) throw new Error(await errorText(r));
  return (await r.json()) as HandoffResponse;
}

/* ---- F-265：需求摘要帶著走（sessionStorage 的 guide_handoff） ---- */

export const HANDOFF_EVENT = "guide-handoff-change";

export function writeHandoff(h: GuideHandoff): void {
  try {
    sessionStorage.setItem(GUIDE_HANDOFF_KEY, JSON.stringify(h));
  } catch {
    /* 存不了就單純跳頁 */
  }
  window.dispatchEvent(new Event(HANDOFF_EVENT));
}

export function readHandoff(): GuideHandoff | null {
  try {
    const raw = sessionStorage.getItem(GUIDE_HANDOFF_KEY);
    if (!raw) return null;
    const h = JSON.parse(raw) as GuideHandoff;
    return typeof h?.summary === "string" && h.summary ? h : null;
  } catch {
    return null;
  }
}

export function clearHandoff(): void {
  try {
    sessionStorage.removeItem(GUIDE_HANDOFF_KEY);
  } catch {
    /* 沒關係 */
  }
  window.dispatchEvent(new Event(HANDOFF_EVENT));
}
