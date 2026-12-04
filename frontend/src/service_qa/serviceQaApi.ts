// 流程 F 客服品質 API（README 18.5；變更文件第 8 節）。用 api.ts 的 authFetch／streamEvents，不改 api.ts。
// 網址加 ?demo=1 時頁面改用 mock.ts（同一個介面），後端沒好也能走完 18.1 流程。
import { ApiError, authFetch, streamEvents } from "../api";
import type { CoachingItem, QaCallDetail, QaCallsResponse, QaEscalateResult, ServiceQaEvent } from "./types";

export type OnQaEvent = (e: ServiceQaEvent) => void;

/** 頁面只透過這個介面拿資料：真的 API 與 mock 都實作它 */
export interface ServiceQaApi {
  calls(): Promise<QaCallsResponse>;
  call(callId: string): Promise<QaCallDetail>;
  /** 「批次品檢」：串流 qa_progress、call_scored（＋一般 AgentEvent） */
  runBatch(onEvent: OnQaEvent): Promise<void>;
  patchCoaching(callId: string, body: { items: CoachingItem[]; note?: string }): Promise<QaCallDetail>;
  /** 「送輔導」：串流，會停在 confirmation_required（send_coaching，客服主管確認） */
  sendCoaching(callId: string, onEvent: OnQaEvent): Promise<void>;
  /** 確認卡按確認／取消（同 /api/actions/{action_id}） */
  decide(actionId: string, sessionId: string, approve: boolean, onEvent: OnQaEvent): Promise<void>;
  escalate(callId: string): Promise<QaEscalateResult>;
  /** 「問 AI」抽屜（同 /api/chat） */
  chat(sessionId: string, message: string, onEvent: OnQaEvent): Promise<void>;
}

async function json<T>(res: Response): Promise<T> {
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    const d = body.detail;
    if (d && typeof d === "object") throw new ApiError(d.detail ?? `HTTP ${res.status}`, res.status, d.code, d.retry_after);
    throw new ApiError(d ?? `HTTP ${res.status}`, res.status, body.code, body.retry_after);
  }
  return res.json() as Promise<T>;
}

const enc = encodeURIComponent;
const stream = (url: string, body: unknown, onEvent: OnQaEvent) => streamEvents(url, body, (e) => onEvent(e as ServiceQaEvent));

export const realApi: ServiceQaApi = {
  calls: () => authFetch("/api/service-qa/calls").then((r) => json<QaCallsResponse>(r)),
  call: (callId) => authFetch(`/api/service-qa/calls/${enc(callId)}`).then((r) => json<QaCallDetail>(r)),
  runBatch: (onEvent) => stream("/api/service-qa/batch/run", {}, onEvent),
  patchCoaching: (callId, body) =>
    authFetch(`/api/service-qa/calls/${enc(callId)}/coaching`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }).then((r) => json<QaCallDetail>(r)),
  // 變更文件第 8 節沒列這條；send_coaching 要確認卡，比照流程 C 的 cpSubmitUrl 用 NDJSON
  sendCoaching: (callId, onEvent) => stream(`/api/service-qa/calls/${enc(callId)}/coaching/send`, {}, onEvent),
  decide: (actionId, sessionId, approve, onEvent) => stream(`/api/actions/${enc(actionId)}`, { session_id: sessionId, approve }, onEvent),
  escalate: (callId) =>
    authFetch(`/api/service-qa/calls/${enc(callId)}/escalate`, { method: "POST" }).then((r) => json<QaEscalateResult>(r)),
  chat: (sessionId, message, onEvent) => stream("/api/chat", { session_id: sessionId, message }, onEvent),
};

