// 流程 E 投研報告的介面約定（README 第 17 節，F-160～F-174）。
// 兩層：Api* ＝後端回應原樣（正本 backend/app/research/types.py 的 public()，欄位名一字不改）；
// 其他（ResearchReport…）＝畫面用的形狀，由 researchApi.ts 的 adaptReport() 從 Api* 轉過來（mock.ts 直接產生這層）。子代理只能「加」。

import type { AgentEvent, CardField } from "../types";

export type RsSeverity = "BLOCK" | "WARN" | "INFO";
/** 月報狀態：起草中 → 審稿中 → 待法遵（客戶版）→ 待發布 → 已發布 */
export type ReportStatus = "drafting" | "reviewing" | "pending_compliance" | "pending_publish" | "published";
export type Stance = "overweight" | "neutral" | "underweight";
/** 6 個資產類別（F-167） */
export type AssetClass = "tw_equity" | "us_equity" | "em_equity" | "ig_bond" | "hy_bond" | "usd";
export type Edition = "advisor" | "client";

/** 一個可引用的事實（數字一定由程式算；F-162、F-165）。ID 例如 D-GL_IG-1M、CH-01-US_EQ */
export interface RsFact {
  fact_id: string;
  label: string;          // 「示範美國投資等級債指數 11 月報酬」
  value: number | string;
  display: string;        // 「+3.3%」
  method: string;         // 「月報酬；資料 market_monthly.json」
  source: string;         // 資料來源標籤
  as_of: string;          // 2026-11-30
}

/** 新聞與事件（F-164，ID N-11-xx） */
export interface RsNews {
  news_id: string;
  date: string;
  title: string;
  body: string;
  topics: string[];
  assets: string[];
  source_label: string;
  cited: boolean;         // 本報告有引用
}

/** 總經數據（F-164，ID MC-xx） */
export interface RsMacro {
  indicator_id: string;
  name: string;
  latest: number;
  previous: number;
  unit: string;
  released_on: string;
  cited: boolean;
}

/** 市場快照一列（F-162，get_market_snapshot） */
export interface SnapshotRow {
  index_id: string;       // GL_IG…（含匯率 USDTWD）
  name: string;
  ret_1m: number;         // 小數，0.033＝3.3%
  ret_3m: number;
  ret_ytd: number;
  ret_1y: number;
  vol_1y: number;
  max_drawdown: number;
  rank_1m: number;
}

/** 顯著變動（F-163，detect_moves） */
export interface Move {
  move_id: string;
  kind: "sigma" | "combo";  // 單一指數超過門檻／組合訊號
  index_id: string | null;
  name: string;
  ret_1m: number | null;
  z: number | null;          // 幾個標準差
  message: string;           // 一句話
  fact_ids: string[];
}

/** 圖表規格（F-165，make_chart）：前端用 SVG 畫 */
export interface ChartSpec {
  chart_id: string;          // CH-01
  type: "bar" | "line";
  title: string;
  unit: "%" | string;
  x_labels: string[];        // bar：類別；line：月份
  series: { name: string; values: number[] }[];  // 數值單位同 unit（% 已乘 100）
  source: string;
  as_of: string;
  fact_ids: string[];
}

/** 資產觀點表一列（F-167，propose_house_view） */
export interface HouseViewRow {
  asset: AssetClass;
  name: string;              // 台股、美股…
  prev: Stance;              // 上月（house_view_prev.json）
  prev_reason: string;
  stance: Stance;            // 本月
  reason: string;
  evidence: string[];        // 證據 ID（D-、N-、MC-）
  changed: boolean;
  ok: boolean;               // R-RS06 通過
  problem: string;           // 不通過時一句話（「證據不足：1 個，至少 2 個」）
  edited_by: "agent" | "researcher";
}

/** 事實區的一句：每句要有出處（R-RS02） */
export interface RsSentence {
  text: string;
  sources: string[];
}

export interface SectionProblem {
  rule_id: string;
  severity: RsSeverity;
  message: string;
  quote?: string;
}

/** 月報一段（第 10 節）：事實區與研究員觀點區分開（鐵律 25） */
export interface RsSection {
  section_id: string;        // 後端 s0～s8；mock 用「01」…「90」
  no: number;
  key: string;               // cover / highlights / market_review / macro_events / moves / house_view / risk_scenarios / talking_points / appendix
  title: string;
  cite_id: string;           // 發布後在知識庫的段落 ID：RS-2026-11-03
  advisor_only: boolean;     // 第 7 段理專面談重點
  facts: RsSentence[];       // 事實
  view: string;              // 研究員觀點
  chart_ids: string[];
  table: { columns: string[]; rows: (string | number)[][]; source: string } | null;
  updated_by: "agent" | "researcher";
  problems: SectionProblem[];
}

/** 一條規則的結果（R-RS01～R-RS10，check_research；格式同 B 的 check_compliance） */
export interface RsRuleResult {
  rule_id: string;
  title: string;
  severity: RsSeverity;
  status: "pass" | "fail";
  message: string;
  section_id: string | null;
  quote: string | null;
  basis: string;             // 依據（一句）
}

export interface RsCheck {
  round: number;
  checked_at: string;
  edition: Edition;
  results: RsRuleResult[];
  block_count: number;
  warn_count: number;
}

/** AI 審稿員的一題（F-169；沿用 A 的 ReviewQuestion 再加 resolution） */
export interface RsReviewQuestion {
  question_id: string;       // RQ-01
  severity: "high" | "medium" | "low";
  section_id: string;
  question: string;
  evidence: string[];        // 證據 ID
  answer: string | null;
  answered_by: string | null;
  answered_at: string | null;
  resolution: "open" | "answered" | "edited";
}

/** 客戶版（F-170）：送流程 C 的共用法遵關卡 */
export interface ClientVersion {
  sections: RsSection[];
  disclaimers: string[];
  generated_at: string;
  compliance_case_id: string | null;     // CP-00x
  compliance_status: "none" | "reviewing" | "signed";
  conclusion: "approve" | "conditional" | "reject" | null;
  conclusion_label: string;               // 「修改後同意」
  revised: boolean;                        // 已換成法遵修訂稿
  check: RsCheck | null;
}

/** 發布（F-171、F-172） */
export interface PublishInfo {
  requested_by: string | null;
  requested_at: string | null;
  pending_action: { action_id: string; title: string; fields: CardField[]; notice?: string } | null;
  published_by: string | null;
  published_at: string | null;
  kb_doc_id: string | null;               // RS-2026-11
}

/** 發布關卡（後端算；前端只顯示） */
export interface PublishGates {
  block_count: number;
  high_open: number;
  compliance_ok: boolean;
  can_publish: boolean;
  reasons: string[];                       // 不能發布的原因，一句一條
}

/** 月報本體（GET /api/research/reports/{id}） */
export interface ResearchReport {
  report_id: string;          // RS-2026-11
  title: string;              // 2026 年 11 月市場月報
  kind: "monthly";
  as_of: string;              // 2026-11-30
  author: string;
  status: ReportStatus;
  status_label: string;
  locked: boolean;
  ai_disclaimer: string;
  session_id: string;         // 「問 AI」與確認卡用
  sections: RsSection[];      // 理專版
  client_version: ClientVersion | null;
  facts: Record<string, RsFact>;
  news: RsNews[];
  macro: RsMacro[];
  snapshot: SnapshotRow[];
  moves: Move[];
  charts: ChartSpec[];
  house_view: HouseViewRow[];
  check: RsCheck | null;      // 最新一次（理專版）
  check_history: RsCheck[];
  review_questions: RsReviewQuestion[];
  publish: PublishInfo;
  gates: PublishGates;
}

/** 報告清單一列（GET /api/research/reports） */
export interface ReportSummary {
  report_id: string;
  title: string;
  as_of: string;
  status: ReportStatus;
  status_label: string;
  block_count: number | null;
  high_open: number | null;
  compliance_status: ClientVersion["compliance_status"];
}

/** 串流事件（跟 /api/chat 同一條 NDJSON；其他照舊 AgentEvent） */
export type ResearchEvent =
  | { type: "report_progress"; step: number; label: string; done: boolean }
  | { type: "section_updated"; report_id: string; section: RsSection; edition?: Edition }
  | { type: "house_view_updated"; report_id: string; house_view: HouseViewRow[] }
  | { type: "check_result"; report_id: string; result: RsCheck }
  | { type: "review_questions"; report_id: string; questions: RsReviewQuestion[] }
  | { type: "report_updated"; report: ResearchReport }
  | AgentEvent;

export const STANCE_LABEL: Record<Stance, string> = { overweight: "加碼", neutral: "中立", underweight: "減碼" };

// ======================= 後端回應原樣（backend/app/research/types.py） =======================

export interface ApiFact {
  fact_id: string;
  kind: "market" | "move" | "chart" | "stress" | "news" | "macro" | "calc" | string;
  label: string;
  value: unknown;
  unit: string;              // pct（小數）／sigma／rank／text…
  as_of: string;
  source: string;
  method: string;
  series_id: string | null;
}

export interface ApiMove {
  move_id: string;
  kind: "sigma" | "combo";
  label: string;
  series_ids: string[];
  direction: "up" | "down" | "mixed";
  return_1m: number | null;
  z: number | null;
  mean: number | null;
  std: number | null;
  threshold: number | null;
  signal_id: string | null;
  returns: Record<string, number>;
  fact_ids: string[];
}

export interface ApiChart {
  chart_id: string;
  chart_type: "bar" | "grouped_bar" | "line";
  title: string;
  categories: string[];
  series: { key: string; name: string; values: (number | null)[] }[];
  unit: string;              // pct（小數）／sigma
  source: string;
  as_of: string;
  note: string;
  fact_ids: string[];
}

export interface ApiViewItem {
  asset_class: AssetClass;
  label: string;
  prev_view: Stance;
  view: Stance;
  reason: string;
  evidence: string[];
  changed: boolean;
  view_label: string;
  prev_view_label: string;
}

export interface ApiHouseView {
  as_of: string;
  prev_report_id: string;
  updated_by: "agent" | "human";
  items: ApiViewItem[];
  changed_count: number;
}

export interface ApiSection {
  section_id: string;        // s0～s8
  no: number;
  key: string;
  title: string;
  fact_text: string;         // 事實區，句中 [ID]
  view_text: string;         // 研究員觀點區
  has_fact: boolean;
  has_view: boolean;
  advisor_only: boolean;
  by: "program" | "agent" | "human";
  max_chars: number | null;
  generated: string[];
  chart_ids: string[];
  version: number;
  updated_at: string;
  kb_id: string;             // RS-2026-11-03
  chars: number;
}

export interface ApiReviewQuestion {
  q_id: string;
  severity: "high" | "medium" | "low";
  section_id: string;
  question: string;
  evidence: string[];
  status: "open" | "replied" | "resolved";
  reply: string;
}

export interface ApiComplianceLink {
  case_id: string;
  status: "not_submitted" | "submitted" | "signed";
  conclusion: "" | "approve" | "conditional" | "reject";
  signed_at: string;
  revised: boolean;
}

/** check_research 的回傳（同 B 的 check_compliance） */
export interface ApiCheck {
  rule_version?: string;
  checked_at: string;
  report_id: string;
  as_of: string;
  edition: Edition;
  results: { rule_id: string; title: string; severity: RsSeverity; status: "pass" | "fail"; message: string; evidence: unknown; basis: unknown }[];
  block_count: number;
  warn_count: number;
  blocks: string[];
  warns: string[];
}

export interface ApiReport {
  report_id: string;
  kind: string;
  title: string;
  period: string;
  as_of: string;
  status: ReportStatus;
  status_label: string;
  author: string;
  author_id: string;
  created_at: string;
  updated_at: string;
  sections: ApiSection[];
  client_sections: ApiSection[];
  house_view: ApiHouseView | null;
  facts: Record<string, ApiFact>;
  moves: ApiMove[];
  charts: ApiChart[];
  last_check: ApiCheck | null;
  check_rounds: number;
  block_count: number;
  warn_count: number;
  review_questions: ApiReviewQuestion[];
  open_high: number;
  compliance: ApiComplianceLink;
  published_by: string;
  published_at: string;
  locked: boolean;
  session_id: string;
  // ---- E2 的工作狀態（tools/research_workbench.py public()）----
  progress: { step: number; label: string; done: boolean }[];
  checks: unknown[];
  edits_since_check: number;
  review_runs: number;
  client_check: ApiCheck | null;
  client_pages: unknown;
  publish_request: { action_id: string; session_id?: string; card: { title: string; fields: CardField[]; notice?: string } } | null;
  publish_problems: string[];
  risk: unknown;
}

export interface ApiReportSummary {
  report_id: string;
  kind: string;
  title: string;
  period: string;
  as_of: string;
  status: ReportStatus;
  status_label: string;
  author: string;
  updated_at: string;
  locked: boolean;
}

/** GET /api/research/reports/{id}/data：右欄「資料」 */
export interface ApiData {
  as_of: string;
  snapshot: {
    rows: { series_id: string; name: string; group?: string; return_1m: number; return_3m: number; return_ytd: number; return_1y: number;
      vol_1y: number; mdd_1y: number; rank_1m: number }[];
  } & Record<string, unknown>;
  moves: ApiMove[];
  news: { news_id: string; date: string; title: string; body: string; topics: string[]; asset_classes: string[]; source: string; cited: boolean }[];
  macro: { indicator_id: string; name: string; unit: string; latest: number; previous: number; released_on: string }[];
  house_view_prev: { report_id: string; as_of: string; items: { asset_class: AssetClass; label: string; view: Stance; reason: string }[] };
}
