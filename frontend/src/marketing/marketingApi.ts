// 流程 D 行銷企劃 API（變更文件第 12 節）。用 authFetch／streamEvents 包，不改 api.ts。
// 網址帶 ?demo=1（#/marketing?demo=1 或 /?demo=1）→ 改用 mock.ts 的假資料，後端沒好也能走完 demo 腳本。
import { ApiError, authFetch, streamEvents } from "../api";
import { adaptCampaign, adaptEvent, adaptOpportunity, adaptSummary, adaptTask } from "./adapt";
import { mock } from "./mock";
import type {
  CampaignGoal,
  Channel,
  LeadStatus,
  MkEvent,
  NewCampaignBody,
  ProductOption,
  SegmentCondition,
} from "./types";

const DEMO_KEY = "mk.demo";

/** ?demo=1 → 假資料模式；記在 sessionStorage，切到別頁（例如流程 B 客戶清單）也還是假資料 */
export function isDemo(): boolean {
  const hashQuery = window.location.hash.split("?")[1] ?? "";
  const on =
    new URLSearchParams(window.location.search).get("demo") === "1" || new URLSearchParams(hashQuery).get("demo") === "1";
  if (on) sessionStorage.setItem(DEMO_KEY, "1");
  return on || sessionStorage.getItem(DEMO_KEY) === "1";
}

async function json<T>(res: Response): Promise<T> {
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    const d = body.detail;
    if (d && typeof d === "object") throw new ApiError(d.detail ?? `HTTP ${res.status}`, res.status, d.code);
    throw new ApiError(d ?? `HTTP ${res.status}`, res.status);
  }
  return res.json() as Promise<T>;
}

const send = (url: string, method: string, body?: unknown) =>
  authFetch(url, {
    method,
    headers: body === undefined ? undefined : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });

const C = (id: string) => `/api/marketing/campaigns/${encodeURIComponent(id)}`;
/** NDJSON 事件先過 adapt（第一行 session 丟掉） */
const asMk = (onEvent: (e: MkEvent) => void) => (e: unknown) => {
  const m = adaptEvent(e);
  if (m) onEvent(m);
};
/** PATCH 回 {…, campaign} 或直接是活動 */
const pickCampaign = (r: { campaign?: unknown } & Record<string, unknown>) => adaptCampaign(r.campaign ?? r);

/** 後端版（路徑：變更文件第 12 節＋D2 的 api_marketing.py） */
const real = {
  campaigns: () => authFetch("/api/marketing/campaigns").then((r) => json<unknown[]>(r)).then((l) => l.map(adaptSummary)),
  campaign: (id: string) => authFetch(C(id)).then((r) => json<unknown>(r)).then(adaptCampaign),
  create: (b: NewCampaignBody) =>
    send("/api/marketing/campaigns", "POST", {
      name: b.name, product_id: b.product_id, objective: b.objective, budget: b.budget,
      period_start: b.start, period_end: b.end, opportunity_id: b.opportunity_id, segment_conditions: b.segment_conditions,
    })
      .then((r) => json<Record<string, unknown>>(r))
      .then(pickCampaign),
  /** 改目標：變更文件沒寫（需要後端補 PATCH /api/marketing/campaigns/{id}）；沒有就回錯誤訊息 */
  patchGoal: (id: string, goal: Partial<CampaignGoal>) =>
    send(C(id), "PATCH", { product_id: goal.product_id, objective: goal.objective, budget: goal.budget, period_start: goal.start, period_end: goal.end })
      .then((r) => json<Record<string, unknown>>(r))
      .then(pickCampaign),
  /** 「AI 產生企劃」：POST /run（不給 message） */
  run: (id: string, onEvent: (e: MkEvent) => void) => streamEvents(`${C(id)}/run`, {}, asMk(onEvent)),
  /** 送法遵檢核／送主管核准／派發名單：同一個 /run，用 message 分 */
  submitCompliance: (id: string, onEvent: (e: MkEvent) => void) => streamEvents(`${C(id)}/run`, { message: "送法遵檢核" }, asMk(onEvent)),
  requestApproval: (id: string, onEvent: (e: MkEvent) => void) => streamEvents(`${C(id)}/run`, { message: "送主管核准" }, asMk(onEvent)),
  dispatch: (id: string, onEvent: (e: MkEvent) => void) => streamEvents(`${C(id)}/run`, { message: "派發名單" }, asMk(onEvent)),
  /** 確認卡：POST /campaigns/{id}/actions/{action_id}；非行銷主管 403 */
  decide: (id: string, actionId: string, approve: boolean, onEvent: (e: MkEvent) => void) =>
    streamEvents(`${C(id)}/actions/${encodeURIComponent(actionId)}`, { approve }, asMk(onEvent)),
  patchSegment: (id: string, conditions: SegmentCondition[]) =>
    send(`${C(id)}/segment`, "PATCH", { conditions }).then((r) => json<Record<string, unknown>>(r)).then(pickCampaign),
  patchCopy: (id: string, channel: Channel, text: string) =>
    send(`${C(id)}/copies/${channel}`, "PATCH", { text }).then((r) => json<Record<string, unknown>>(r)).then(pickCampaign),
  /** 手動加回：R-MK01～03 → 409、沒理由 → 400（錯誤訊息直接顯示） */
  addBack: (id: string, customerId: string, reason: string) =>
    send(`${C(id)}/audience/${encodeURIComponent(customerId)}`, "POST", { reason }).then((r) => json<Record<string, unknown>>(r)).then(pickCampaign),
  opportunities: () => authFetch("/api/marketing/opportunities").then((r) => json<unknown[]>(r)).then((l) => l.map(adaptOpportunity)),
  /** 商品貨架：變更文件沒寫（需要後端補 GET /api/marketing/products）；沒有就空陣列，目標步驟只顯示活動本身的商品 */
  products: () =>
    authFetch("/api/marketing/products")
      .then((r) => json<ProductOption[]>(r))
      .catch(() => [] as ProductOption[]),
  tasks: () => authFetch("/api/marketing/tasks").then((r) => json<unknown[]>(r)).then((l) => l.map(adaptTask)),
  patchTask: (taskId: string, body: { status: LeadStatus; opt_out?: boolean; note?: string }) =>
    send(`/api/marketing/tasks/${encodeURIComponent(taskId)}`, "PATCH", body).then((r) => json<unknown>(r)).then(adaptTask),
  /** 問 AI：沿用 /api/chat，session 用活動的 session_id */
  chat: (sessionId: string, message: string, onEvent: (e: MkEvent) => void) =>
    streamEvents("/api/chat", { session_id: sessionId, message }, asMk(onEvent)),
};

export type MkApi = typeof real;

/** 依網址決定用後端還是假資料 */
export function mkApi(): MkApi {
  return isDemo() ? mock : real;
}

/** 理專標記結果後通知流程 B 客戶清單重抓 */
export const TASKS_EVENT = "marketing:tasks-changed";
