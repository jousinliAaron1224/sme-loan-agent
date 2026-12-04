// 流程 C 前端的資料層：真後端（api.ts 的 cp* 函式＋authFetch）或 ?demo=1 的假資料（mock.ts），畫面只認這個介面。
// 需要但 api.ts 沒有的：案件原檔 GET /api/compliance/reviews/{id}/file、看依據的段落文字（用 /api/kb/docs/{doc_id} 拼）。
import { api, authFetch } from "../api";
import type { AgentEvent, Citation, Health, KBPassage, UploadInfo } from "../types";
import type { ComplianceEvent, CpVersion, Notice, RegUpdate, ReviewCase, VersionDiff } from "./types";

export type CpEvent = AgentEvent | ComplianceEvent;
export type OnEvent = (e: CpEvent) => void;

/** 串流或 API 錯誤，帶 HTTP 狀態（403＝角色不對，例如法遵專員按核決確認） */
export class CpError extends Error {
  constructor(message: string, public status = 0) {
    super(message);
  }
}

export interface CpClient {
  demo: boolean;
  health(): Promise<Health | null>;
  reset(): Promise<void>;
  cases(): Promise<ReviewCase[]>;
  getCase(id: string): Promise<ReviewCase>;
  create(body: { title: string; submitter_dept: string; purpose: string; doc_type?: string; file_id?: string; text?: string }): Promise<ReviewCase>;
  upload(file: File): Promise<UploadInfo>;
  decide(caseId: string, findingId: string, body: { decision: "accept" | "edit" | "reject" | "pending"; text?: string; reason?: string }): Promise<ReviewCase>;
  revise(caseId: string): Promise<ReviewCase>;
  diff(caseId: string, from: number, to: number): Promise<VersionDiff>;
  run(caseId: string, onEvent: OnEvent): Promise<void>;
  submit(caseId: string, body: { conclusion: string; comment: string }, onEvent: OnEvent): Promise<void>;
  regs(): Promise<RegUpdate[]>;
  getReg(id: string): Promise<RegUpdate>;
  addReg(body: { source: string; title: string; full_text?: string; file_id?: string; date?: string }): Promise<RegUpdate>;
  patchOb(regId: string, obId: string, body: { coverage?: string; owner_dept?: string; amendment?: Record<string, string> }): Promise<RegUpdate>;
  regRun(regId: string, onEvent: OnEvent): Promise<void>;
  notice(regId: string, onEvent: OnEvent): Promise<void>;
  notices(): Promise<Notice[]>;
  /** 確認卡的確認／取消（/api/actions/{id}） */
  action(actionId: string, sessionId: string, approve: boolean, onEvent: OnEvent): Promise<void>;
  /** 「問 AI」抽屜（/api/chat） */
  chat(sessionId: string, message: string, onEvent: OnEvent): Promise<void>;
  /** 原檔（PDF／圖片）；拿不到回 null → 畫面退回逐頁文字 */
  file(c: ReviewCase, v: CpVersion): Promise<Blob | null>;
  /** 看依據：KB 段落 → 出處抽屜 */
  passage(id: string): Promise<Citation>;
}

async function errorOf(res: Response): Promise<CpError> {
  const body = await res.json().catch(() => ({}));
  const d = body.detail;
  const msg = typeof d === "string" ? d : d && typeof d === "object" ? d.detail ?? `HTTP ${res.status}` : `HTTP ${res.status}`;
  return new CpError(msg, res.status);
}

/** 跟 api.ts 的 streamEvents 一樣逐行讀 NDJSON，但錯誤保留 HTTP 狀態 */
export async function streamNd(url: string, body: unknown, onEvent: OnEvent): Promise<void> {
  const res = await authFetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  if (!res.ok || !res.body) throw await errorOf(res);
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
      if (line) onEvent(JSON.parse(line) as CpEvent);
    }
  }
  if (buffer.trim()) onEvent(JSON.parse(buffer) as CpEvent);
}

async function getBlob(url: string): Promise<Blob | null> {
  try {
    const res = await authFetch(url);
    if (!res.ok) return null;
    return await res.blob();
  } catch {
    return null;
  }
}

/** KB 段落 ID（KB-REG-08-03）→ 文件 ID（KB-REG-08） */
export const docIdOf = (passageId: string) => passageId.replace(/-\d{2}$/, "");

/** 從整份文件的 Markdown 拼出某一節的文字（後端沒有「單一段落」API，盡量找；找不到給開頭） */
export function sectionText(body: string, section: string): string {
  const last = section.split(" > ").pop()?.trim() ?? "";
  const lines = body.split("\n");
  const start = last ? lines.findIndex((l) => /^#{1,6}\s/.test(l) && l.includes(last)) : -1;
  if (start < 0) return body.slice(0, 600);
  const level = (lines[start].match(/^#+/) ?? ["#"])[0].length;
  const out: string[] = [];
  for (let i = start + 1; i < lines.length; i++) {
    const m = lines[i].match(/^(#+)\s/);
    if (m && m[1].length <= level) break;
    out.push(lines[i]);
  }
  return out.join("\n").trim() || body.slice(0, 600);
}

export function realClient(): CpClient {
  return {
    demo: false,
    health: () => api.health().catch(() => null),
    reset: async () => {
      await api.reset();
    },
    cases: () => api.cpCases(),
    getCase: (id) => api.cpCase(id),
    create: (body) => api.cpCreate(body),
    upload: (file) => api.upload(file, ""),
    decide: (c, f, body) => api.cpDecide(c, f, body),
    revise: (c) => api.cpRevise(c),
    diff: (c, a, b) => api.cpDiff(c, a, b),
    run: (c, on) => streamNd(api.cpRunUrl(c), {}, on),
    submit: (c, body, on) => streamNd(api.cpSubmitUrl(c), body, on),
    regs: () => api.cpRegs(),
    getReg: (id) => api.cpReg(id),
    addReg: (body) => api.cpAddReg(body),
    patchOb: (r, o, body) => api.cpPatchObligation(r, o, body),
    regRun: (r, on) => streamNd(api.cpRegRunUrl(r), {}, on),
    notice: (r, on) => streamNd(api.cpNoticeUrl(r), {}, on),
    notices: () => api.cpNotices(),
    action: (id, sid, approve, on) => streamNd(`/api/actions/${encodeURIComponent(id)}`, { session_id: sid, approve }, on),
    chat: (sid, message, on) => streamNd("/api/chat", { session_id: sid, message }, on),
    file: async (c, v) => {
      // 上傳的版本：/api/uploads/{file_id}；範例檔：/api/compliance/reviews/{id}/file（③ 要提供，沒有就退回文字模式）
      if (v.file_id) return getBlob(`/api/uploads/${encodeURIComponent(v.file_id)}`);
      if (c.file_kind === "text") return null;
      return getBlob(`/api/compliance/reviews/${encodeURIComponent(c.case_id)}/file`);
    },
    passage: async (id) => {
      try {
        const doc = await api.kbDoc(docIdOf(id));
        const meta = doc.passage_list.find((p) => p.id === id);
        if (!meta) return { id, valid: false, passage: null };
        const passage: KBPassage = {
          id, doc_id: doc.doc_id, title: doc.title, category: doc.category, version: doc.version,
          effective_date: doc.effective_date, section: meta.section, text: sectionText(doc.body, meta.section),
        };
        return { id, valid: true, passage };
      } catch {
        return { id, valid: false, passage: null };
      }
    },
  };
}
