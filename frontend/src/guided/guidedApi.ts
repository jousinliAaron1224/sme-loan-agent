// F-284 引導式工作頁 API（/api/{module}/guided/{subject_id}），共用 router 在 backend/app/guided/api.py。
import { authFetch } from "../api";
import type { GuidedEvent, GuidedState, GuidedStreamEvent, ModuleId } from "./types";

const base = (m: ModuleId, id: string) => `/api/${m}/guided/${encodeURIComponent(id)}`;

export async function getGuided(m: ModuleId, id: string): Promise<GuidedState> {
  const r = await authFetch(base(m, id));
  if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail ?? `HTTP ${r.status}`);
  return r.json();
}

async function stream(url: string, body: unknown, on: (e: GuidedStreamEvent) => void): Promise<void> {
  const res = await authFetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  if (!res.ok || !res.body) throw new Error((await res.json().catch(() => ({}))).detail ?? `HTTP ${res.status}`);
  const reader = res.body.getReader();
  const dec = new TextDecoder();
  let buf = "";
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    buf += dec.decode(value, { stream: true });
    let nl: number;
    while ((nl = buf.indexOf("\n")) >= 0) {
      const line = buf.slice(0, nl).trim();
      buf = buf.slice(nl + 1);
      if (line) on(JSON.parse(line) as GuidedStreamEvent);
    }
  }
  if (buf.trim()) on(JSON.parse(buf) as GuidedStreamEvent);
}

export const sendEvent = (m: ModuleId, id: string, event: GuidedEvent, value: Record<string, unknown> | undefined, on: (e: GuidedStreamEvent) => void) =>
  stream(`${base(m, id)}/event`, { event, value }, on);

export const sendChat = (m: ModuleId, id: string, text: string, on: (e: GuidedStreamEvent) => void) => stream(`${base(m, id)}/chat`, { text }, on);
