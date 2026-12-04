// 流程 D 行銷企劃：前端型別（README 變更 2026-12-04 行銷企劃 Agent 第 6～13 節）。
// 回應欄位以後端 backend/app/marketing/types.py 為正本；前端先照變更文件定義，合併時由主代理對齊。只「加」不改名。
import type { AgentEvent, CardField } from "../types";

/** 活動狀態：企劃中 → 待法遵 → 待主管 → 已派發 → 已結案 */
export type CampaignStatus = "planning" | "compliance" | "approval" | "dispatched" | "closed";
/** 通路：理專話術、LINE、簡訊、EDM */
export type Channel = "advisor_script" | "line" | "sms" | "edm";
/** 活動目的：轉配置／邀約更新 KYC／健診／新商品 */
export type Objective = "reallocate" | "kyc_update" | "checkup" | "new_product" | "reactivate";
/** 中欄五步驟 */
export type StepKey = "goal" | "segment" | "audience" | "copy" | "launch";
export type Severity = "BLOCK" | "WARN" | "INFO";

/** 客群條件（Agent 只能出結構化條件，程式算人數；鐵律 23） */
export type CondOp = "between" | ">" | ">=" | "<" | "<=" | "=" | "in" | "not_in";
export interface SegmentCondition {
  field: string; // age, segment, aum, cash_ratio, td_maturity_month, risk_profile, holdings
  op: CondOp;
  value: number | string | (number | string)[];
  /** 後端給的中文 chip 文字（例如「年齡 35～64」）；沒有就前端自己組 */
  label?: string;
}

export interface Bucket {
  label: string;
  count: number;
}

export interface Segment {
  conditions: SegmentCondition[];
  count: number;
  profile: { age: Bucket[]; aum: Bucket[]; risk: Bucket[] };
}

/** 漏斗的一層：剔掉幾個人、剩幾個人、因為哪一條 */
export interface FunnelLayer {
  rule_id: string;
  label: string;
  removed: number;
  remaining: number;
  /** 例如 R-MK03「另列需先更新 KYC 清單」 */
  note?: string;
}

export interface AdvisorCount {
  advisor_id: string;
  advisor_name: string;
  count: number;
  /** 超過 max_leads_per_advisor 排到下一波的人數（R-MK09） */
  queued: number;
}

export interface Funnel {
  matched: number;
  layers: FunnelLayer[];
  final: number;
  by_advisor: AdvisorCount[];
  /** 不剔除、只限通路的規則（R-MK04 高齡限面談、R-MK06 未同意行銷限理專） */
  channel_limits: { rule_id: string; label: string; count: number }[];
  queued: number;
}

export interface AudienceRow {
  customer_id: string;
  masked_name: string; // 「王○民」
  segment: string;
  segment_name: string;
  advisor_id: string;
  advisor_name: string;
  channels: Channel[];
  flags: string[]; // 例如 ["R-MK04"]
  added_back?: { reason: string } | null;
}

export interface ExcludedRow {
  customer_id: string;
  masked_name: string;
  advisor_name: string;
  rule_id: string;
  reason: string;
  /** R-MK01～R-MK03 一律 false（不能手動加回） */
  can_add_back: boolean;
}

export interface EstimateLine {
  key: string;
  label: string;
  value: number;
  unit: string; // "人"、"%"、"元"、"倍"
  how: string; // 怎麼算的
}

export interface Estimate {
  reach: number;
  response_rate: number; // 0.185
  responses: number;
  conversion_rate: number; // 0.042
  conversions: number;
  new_aum: number; // 元
  cost: number; // 元
  revenue: number; // 元
  roi: number; // 倍
  low_sample: boolean;
  sample_size: number;
  lines: EstimateLine[];
}

export interface CopyCheck {
  rule_id: string;
  severity: Severity;
  message: string;
  quote?: string;
  suggestion?: string;
}

export interface CopyVersion {
  version: number;
  text: string;
  by: "agent" | "user" | "compliance";
  status: "pass" | "warn" | "block";
  checks: CopyCheck[];
  at: string;
}

export interface MkCopy {
  channel: Channel;
  text: string;
  version: number;
  status: "pass" | "warn" | "block";
  checks: CopyCheck[];
  char_count: number;
  history: CopyVersion[];
  revised_by_compliance: boolean;
}

export type MkComplianceStatus = "none" | "reviewing" | "approve" | "conditional" | "reject";
export interface MkCompliance {
  case_id: string | null;
  status: MkComplianceStatus;
  status_label: string;
  submitted_at?: string;
  decided_at?: string;
  /** 法遵「修改後同意」的修訂處（文案已自動換成修訂稿） */
  revisions?: { channel: Channel; before: string; after: string }[];
}

export interface MkApproval {
  status: "none" | "pending" | "approved" | "rejected";
  status_label: string;
  by?: string;
  at?: string;
}

export interface AdvisorProgress {
  advisor_id: string;
  advisor_name: string;
  leads: number;
  contacted: number;
  interested: number;
  declined: number;
}

export interface MkDispatch {
  dispatched_at: string;
  by: string;
  total: number;
  queued: number;
  per_advisor: AdvisorProgress[];
  /** 全部理專合計（後端只給總數時用） */
  overall?: { contacted: number; interested: number; declined: number; todo: number };
}

/** 等行銷主管確認的動作（submit_plan_for_approval／dispatch_leads 的確認卡） */
export interface PendingAction {
  action_id: string;
  tool: string;
  card: { title: string; fields: CardField[]; notice?: string };
}

export interface PlanSection {
  section_id: string; // background, segment, screening, product, channels, estimate, schedule, risks
  title: string;
  text: string;
  by: "program" | "agent" | "both";
}

export interface ProgressItem {
  no: number; // 1～7（變更文件第 7 節）
  label: string;
  state: "todo" | "running" | "done" | "error";
}

export interface CampaignGoal {
  product_id: string;
  product_name: string;
  product_rr: number;
  objective: Objective;
  objective_label: string;
  budget: number; // 元
  start: string; // YYYY-MM-DD
  end: string;
}

export interface Campaign {
  campaign_id: string;
  name: string;
  status: CampaignStatus;
  status_label: string;
  owner_name: string;
  created_at: string;
  updated_at: string;
  opportunity_id: string | null;
  goal: CampaignGoal;
  segment: Segment | null;
  funnel: Funnel | null;
  audience: AudienceRow[];
  excluded: ExcludedRow[];
  kyc_renew: ExcludedRow[];
  estimate: Estimate | null;
  copies: MkCopy[];
  plan: PlanSection[];
  compliance: MkCompliance;
  approval: MkApproval;
  dispatch: MkDispatch | null;
  pending_actions: PendingAction[];
  progress: ProgressItem[];
  /** 「AI 產生企劃」「問 AI」與確認卡（/api/actions）用的 session */
  session_id: string;
}

/** GET /api/marketing/campaigns 的一列 */
export interface CampaignSummary {
  campaign_id: string;
  name: string;
  status: CampaignStatus;
  status_label: string;
  audience_count: number | null;
  compliance_status: MkComplianceStatus;
  updated_at: string;
}

/** GET /api/marketing/opportunities（OP-01～OP-05，純程式） */
export interface Opportunity {
  opportunity_id: string; // "OP-01"
  title: string;
  count: number;
  why: string;
  objective: Objective;
  product_ids: string[];
  product_names: string[];
  conditions: SegmentCondition[];
}

/** 商品貨架（目標步驟的下拉） */
export interface ProductOption {
  product_id: string;
  name: string;
  rr: number;
  type: string;
}

/** 理專的行銷任務（GET /api/marketing/tasks） */
export type LeadStatus = "todo" | "contacted" | "interested" | "declined";
export interface LeadTask {
  task_id: string;
  campaign_id: string;
  campaign_name: string;
  tag: string; // 活動標籤，例如「年底定存」
  customer_id: string;
  customer_name: string;
  advisor_id: string;
  status: LeadStatus;
  opt_out: boolean;
  due: string;
  updated_at: string;
}

export interface NewCampaignBody {
  name?: string;
  opportunity_id?: string;
  product_id?: string;
  objective?: Objective;
  budget?: number;
  start?: string;
  end?: string;
  segment_conditions?: SegmentCondition[];
}

/** 串流事件：沿用 AgentEvent，再加流程 D 的五種（變更文件第 12 節）＋ campaign_updated（整份活動，可選） */
export type MkEvent =
  | AgentEvent
  | { type: "campaign_progress"; campaign_id: string; no: number; label: string; state: ProgressItem["state"] }
  | { type: "segment_updated"; campaign_id: string; segment: Segment }
  | { type: "funnel_updated"; campaign_id: string; funnel: Funnel; audience?: AudienceRow[]; excluded?: ExcludedRow[]; kyc_renew?: ExcludedRow[] }
  | { type: "estimate_updated"; campaign_id: string; estimate: Estimate }
  | { type: "copy_checked"; campaign_id: string; copy: MkCopy; passed: boolean }
  | { type: "campaign_updated"; campaign: Campaign };
