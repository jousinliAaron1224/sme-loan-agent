// 投研報告 API（README 17.x；後端 backend/app/api_research.py，前綴 /api/research）：用 api.ts 的 authFetch／streamEvents 包，不改 api.ts。
// 網址帶 ?demo=1（#/research?demo=1 或 /?demo=1#/research）時改用 mock.ts 的假資料，後端沒好也能走完 demo 腳本。
// 後端回應是 Api*（types.ts），經 adapt.ts 轉成畫面用的 ResearchReport。
import { ApiError, authFetch, streamEvents } from "../api";
import { adaptCheck, adaptReport, adaptSummary } from "./adapt";
import { mockApi } from "./mock";
import type { ApiCheck, ApiData, ApiReport, ApiReportSummary, AssetClass, ReportSummary, ResearchEvent, ResearchReport, RsSentence, Stance } from "./types";

const BASE = "/api/research/reports";
const enc = encodeURIComponent;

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

export type StreamKind = "draft" | "review" | "client" | "publish";

export interface ResearchApi {
  list(): Promise<ReportSummary[]>;
  get(reportId: string): Promise<ResearchReport>;
  /** ＋ 新報告（P0 只有市場月報） */
  create(body: { kind: "monthly"; as_of: string }): Promise<ResearchReport>;
  /** 研究員改段落（觀點或事實句） */
  patchSection(reportId: string, sectionId: string, body: { view?: string; facts?: RsSentence[] }): Promise<ResearchReport>;
  /** 研究員改觀點表一列（證據 ID 不存在 → 400） */
  patchHouseView(reportId: string, asset: AssetClass, body: { stance: Stance; reason: string; evidence: string[] }): Promise<ResearchReport>;
  /** 研究員回覆 AI 審稿員的一題 */
  answerQuestion(reportId: string, questionId: string, answer: string): Promise<ResearchReport>;
  /** 按鈕驅動的動作：AI 起草／AI 審稿／產生客戶版並送法遵／送主管發布（確認卡）。事件逐一回呼 */
  run(kind: StreamKind, reportId: string, onEvent: (e: ResearchEvent) => void): Promise<void>;
  /** 「重寫這段」：後端沒有專用 API，走「問 AI」請 Agent 改那一段 */
  rewrite(reportId: string, sectionId: string, instruction: string, onEvent: (e: ResearchEvent) => void): Promise<void>;
  /** 發布確認卡：只有研究主管能按（研究員 403，卡片不會被用掉） */
  decide(reportId: string, approve: boolean, comment: string, onEvent: (e: ResearchEvent) => void): Promise<void>;
  /** 右下角「問 AI」 */
  chat(reportId: string, message: string, onEvent: (e: ResearchEvent) => void): Promise<void>;
  /** 客戶版法遵狀態同步（流程 C 核決後） */
  syncCompliance(reportId: string): Promise<ResearchReport>;
}

/** 後端串流事件：帶 report（Report.public()）的一律轉成 report_updated；其他投研事件已含在 report 裡就略過 */
function adaptEvent(onEvent: (e: ResearchEvent) => void) {
  return (raw: unknown) => {
    const e = raw as { type: string } & Record<string, unknown>;
    const rep = e.report as ApiReport | undefined;
    if (rep && typeof rep === "object" && "sections" in rep) onEvent({ type: "report_updated", report: adaptReport(rep) });
    if (e.type === "report_updated") return;
    if (e.type === "report_progress") return onEvent({ type: "report_progress", step: Number(e.step), label: String(e.label ?? ""), done: e.done !== false });
    if (e.type === "check_result" && !rep && e.result) {
      const c = adaptCheck(e.result as ApiCheck, Number((e.result as { round?: number }).round ?? 0));
      return c && onEvent({ type: "check_result", report_id: String(e.report_id ?? ""), result: c });
    }
    if (["section_updated", "house_view_updated", "check_result"].includes(e.type) || (e.type === "review_questions" && "report_id" in e)) return;
    onEvent(e as ResearchEvent);
  };
}

const getData = (id: string) => authFetch(`${BASE}/${enc(id)}/data`).then((r) => (r.ok ? (r.json() as Promise<ApiData>) : null)).catch(() => null);
const fromBody = (b: ApiReport | { report: ApiReport }) => adaptReport("report" in b ? b.report : b);

/** 不是串流的動作（AI 審稿、產生客戶版）：包成進度事件＋report_updated，畫面跟串流一樣處理 */
async function asEvents(steps: string[], onEvent: (e: ResearchEvent) => void, call: () => Promise<{ report: ApiReport }>) {
  onEvent({ type: "report_progress", step: 1, label: steps[0], done: false });
  const out = await call();
  steps.forEach((label, i) => onEvent({ type: "report_progress", step: i + 1, label, done: true }));
  onEvent({ type: "report_updated", report: adaptReport(out.report, await getData(out.report.report_id)) });
  onEvent({ type: "done", status: "completed" });
}

const realApi: ResearchApi = {
  list: () => authFetch(BASE).then((r) => json<ApiReportSummary[]>(r)).then((rows) => rows.map(adaptSummary)),
  get: async (id) => {
    const [rep, data] = await Promise.all([authFetch(`${BASE}/${enc(id)}`).then((r) => json<ApiReport>(r)), getData(id)]);
    return adaptReport(rep, data);
  },
  create: (body) => send(BASE, "POST", body).then((r) => json<ApiReport | { report: ApiReport }>(r)).then(fromBody),
  patchSection: (id, sid, body) =>
    send(`${BASE}/${enc(id)}/sections/${enc(sid)}`, "PATCH", {
      ...(body.view !== undefined ? { view_text: body.view } : {}),
      ...(body.facts ? { fact_text: body.facts.map((f) => `${f.text}${f.sources.map((s) => `[${s}]`).join("")}`).join("\n") } : {}),
    }).then((r) => json<{ report: ApiReport }>(r)).then((b) => realApi.get(b.report.report_id)),
  patchHouseView: async (id, asset, body) => {
    const cur = await authFetch(`${BASE}/${enc(id)}`).then((r) => json<ApiReport>(r));
    const views = (cur.house_view?.items ?? []).map((i) =>
      i.asset_class === asset
        ? { asset_class: asset, view: body.stance, reason: body.reason, evidence: body.evidence }
        : { asset_class: i.asset_class, view: i.view, reason: i.reason, evidence: i.evidence });
    await send(`${BASE}/${enc(id)}/house-view`, "PUT", { views }).then((r) => json<unknown>(r));
    return realApi.get(id);
  },
  answerQuestion: (id, qid, answer) =>
    send(`${BASE}/${enc(id)}/review/${enc(qid)}/answer`, "POST", { answer }).then((r) => json<{ report: ApiReport }>(r)).then(() => realApi.get(id)),
  run: (kind, id, onEvent) => {
    if (kind === "review")
      return asEvents(["讀報告與 facts", "找可能被質疑的地方", "提出問題"], onEvent, () => send(`${BASE}/${enc(id)}/review`, "POST", {}).then((r) => json<{ report: ApiReport }>(r)));
    if (kind === "client")
      return asEvents(["產生客戶版", "客戶版規則檢查", "送法遵（流程 C）"], onEvent, () => send(`${BASE}/${enc(id)}/client`, "POST", {}).then((r) => json<{ report: ApiReport }>(r)));
    return streamEvents(`${BASE}/${enc(id)}/${kind}`, {}, adaptEvent(onEvent));
  },
  rewrite: (id, sid, instruction, onEvent) =>
    streamEvents(`${BASE}/${enc(id)}/chat`, { message: `請重寫段落 ${sid}：${instruction}（只改這一段，事實句保留出處）` }, adaptEvent(onEvent)),
  decide: (id, approve, comment, onEvent) => streamEvents(`${BASE}/${enc(id)}/publish/decision`, { approve, comment }, adaptEvent(onEvent)),
  chat: (id, message, onEvent) => streamEvents(`${BASE}/${enc(id)}/chat`, { message }, adaptEvent(onEvent)),
  syncCompliance: (id) => send(`${BASE}/${enc(id)}/compliance/sync`, "POST", {}).then((r) => json<{ report: ApiReport }>(r)).then(() => realApi.get(id)),
};

/** ?demo=1：網址列的 query 或 hash 裡的 query 都算 */
export function isDemo(params?: Record<string, string>): boolean {
  if (params?.demo === "1") return true;
  if (new URLSearchParams(window.location.search).get("demo") === "1") return true;
  const q = window.location.hash.split("?")[1] ?? "";
  return new URLSearchParams(q).get("demo") === "1";
}

export function researchApi(demo: boolean): ResearchApi {
  return demo ? mockApi : realApi;
}
