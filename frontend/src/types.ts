// 後端 /api 的資料型別（對應 backend/app/main.py 與 backend/app/agent/loop.py 的事件）

export interface CustomerSummary {
  customer_id: string;
  type: "individual" | "business";
  name: string;
  subtitle: string;
}

export interface Account {
  account_id: string;
  account_number: string;
  type: string;
  balance: number;
}

export interface CustomerDetail {
  customer: Record<string, unknown> & { customer_id: string; name: string; type: string };
  accounts: Account[];
}

export interface Health {
  llm_provider: string;
  model: string;
  llm_error: string | null;
  as_of: string;
}

/** 上傳結果（POST /api/uploads） */
export interface UploadInfo {
  file_id: string;
  filename: string;
  kind: "image" | "pdf" | "audio";
  size: number;
  url: string;
  duration_seconds: number | null;
  notice: string;
}

export interface TranscriptSegment {
  speaker: string;
  start: number;
  end: number;
  text: string;
}

/** 面談紀錄（F-32、F-33、F-37）：transcribe_meeting＋summarize_meeting 的結果 */
export interface MeetingState {
  upload?: UploadInfo;
  transcript?: { service: string; mode: string; segments: TranscriptSegment[]; source?: string; fallback?: string; error?: string;
    input_guardrail?: { action: string; findings: { type: string; text: string; reason?: string }[] } };
  summary?: { service: string; mode: string; speaker_roles: Record<string, string>; summary?: string;
    points: { category: string; text: string; time: string }[];
    kyc_gaps: { kyc_profile: string; stated: string; evidence: string; message: string; action?: string }[];
    sentiment?: { service: string; mode?: string; negative?: { time: string; text: string }[]; error?: string } };
}

/** AWS 服務狀態（F-35，GET /api/cloud/status） */
export interface CloudService {
  service: string;
  label: string;
  mode: "aws" | "mock";
  state: string;
  state_label: string;
  light: "green" | "gray" | "red";
  message: string;
  updated_at: string;
}

export interface CloudStatus {
  mode: "aws" | "mock";
  region: string;
  disabled: string[];
  checked_at: string | null;
  services: CloudService[];
}

export interface CardField {
  label: string;
  value: string;
}

/** 知識庫段落（search_bank_docs 回傳的 passages，與 message 事件的 citations[].passage） */
export interface KBPassage {
  id: string;
  doc_id: string;
  title: string;
  category: string;
  version: string;
  effective_date: string;
  section: string;
  text: string;
}

/** 回覆中的一個引用：valid=false 代表這一輪沒有搜到這個 ID（出處無效） */
export interface Citation {
  id: string;
  valid: boolean;
  passage: KBPassage | null;
}

/** GET /api/kb/docs 的一筆（F-17） */
export interface KBDocSummary {
  doc_id: string;
  title: string;
  category: string;
  audience: string[];
  version: string;
  effective_date: string;
  passages: number;
}

/** GET /api/kb/docs/{doc_id}（F-17） */
export interface KBDocDetail extends KBDocSummary {
  body: string;
  passage_list: { id: string; section: string }[];
}

/** GET /api/workflows（F-19） */
export interface Workflow {
  workflow_id: "retail_demo" | "wealth_proposal";
  name: string;
  description: string;
  user_role: string;
  tools: string[];
  samples: string[];
}

/** GET /api/wealth/clients（F-26 客戶清單） */
export interface WealthClient {
  customer_id: string;
  name: string;
  age: number;
  is_elderly: boolean;
  risk_profile: string;
  kyc_expires_on: string;
  kyc_status: "valid" | "expiring" | "expired";
  kyc_days_left: number;
  investable_assets: number;
  objective: string;
}

/** 合規檢查一條規則的結果（F-23） */
export interface RuleResult {
  rule_id: string;
  title?: string;
  severity: "BLOCK" | "WARN" | "INFO";
  status: "pass" | "fail";
  message: string;
  evidence?: Record<string, unknown>;
  basis?: string[];
}

export interface ComplianceResult {
  rule_version?: string;
  checked_at?: string;
  plan_id: string;
  round: number;
  case_id?: string; // 流程 A（授信）才有
  trigger?: string; // 流程 A：RM 在畫面上改段落或回覆審查員後自動重檢
  results: RuleResult[];
  block_count: number;
  warn_count: number;
  blocks: string[];
  warns: string[];
}

export interface ProposalSection {
  section_id: string;
  title: string;
  writable: boolean;
  text: string;
  addresses: string[];
  data: Record<string, unknown>;
  updated_by: string;
  check: { ok?: boolean; problems?: { kind: string; rule_id: string; text: string; message: string }[] };
}

/** 建議書（F-24） */
export interface Proposal {
  proposal_id: string;
  customer_id: string;
  client_name: string;
  advisor_name: string;
  as_of: string;
  status: string;
  status_label: string;
  locked: boolean;
  sections: ProposalSection[];
  plans: Record<string, Record<string, unknown>>;
  recommended_plan_id: string;
  compliance_history: ComplianceResult[];
  revision_round: number;
  unaddressed_warns: string[];
  citations: Record<string, KBPassage>;
  review: ReviewInfo;
  review_history: ReviewInfo[];
  /** 流程 A 的授信報告（F-63）才有：kind = "credit" */
  kind?: string;
  case_id?: string;
  review_questions?: ReviewQuestion[];
  case_override?: Record<string, unknown>;
}

/** 流程 A：AI 審查員的一題（F-64）；answer 只能由 RM 透過 API 回覆 */
export interface ReviewQuestion {
  question_id: string;
  severity: "high" | "medium" | "low";
  section_id: string;
  question: string;
  evidence: { label: string; value: unknown }[];
  answer?: string | null;
  answered_at?: string | null;
}

/** 流程 A：授信案件清單的一列（F-50） */
export interface CreditCase {
  case_id: string;
  customer_id: string;
  borrower_name: string;
  requested_amount: number;
  facility_type: string;
  purpose_text: string;
  secured: boolean;
  status: string;
  status_label: string;
  flag_count: number | null;
  interested_party: boolean;
}

/** 流程 A：審查部待審清單（F-70） */
export interface CreditQueueRow {
  report_id: string;
  case_id: string;
  borrower_name: string;
  rm_name: string;
  status: string;
  status_label: string;
  submitted_at: string;
  amount: number | null;
  rating: number | null;
  approval_level: string | null;
  block_count: number | null;
  warn_count: number | null;
}

/** 送出／覆核資訊（F-28） */
export interface ReviewInfo {
  submitted_by?: string;
  submitted_at?: string;
  note?: string;
  decision?: string;
  comment?: string;
  reviewer?: string;
  reviewed_at?: string;
}

/** 主管覆核清單的一列（F-28） */
export interface ReviewRow {
  proposal_id: string;
  customer_id: string;
  client_name: string;
  advisor_name: string;
  status: string;
  status_label: string;
  submitted_at: string;
  plan_name: string;
  prr: number | null;
  block_count: number | null;
  warn_count: number | null;
  warns: string[];
}

/** 稽核紀錄（只增不改） */
export interface AuditEntry {
  at: string;
  actor: string;
  action: string;
  proposal_id: string;
  detail: Record<string, unknown>;
}

export type AgentEvent =
  | { type: "turn_start"; provider: string; model: string }
  | { type: "thought"; text: string }
  | { type: "tool_call"; call_id: string; tool: string; input: Record<string, unknown>; requires_confirmation: boolean }
  | { type: "tool_result"; call_id: string; tool: string; ok: boolean; summary: string; result: unknown; decision?: string }
  | { type: "confirmation_required"; action_id: string; call_id: string; tool: string; input: Record<string, unknown>; card: { title: string; fields: CardField[]; editable?: CardEditable; notice?: string } }
  | { type: "message"; text: string; citations: Citation[] }
  | { type: "proposal_updated"; proposal_id: string; changed: string[]; proposal: Proposal }
  | { type: "compliance_result"; proposal_id: string; result: ComplianceResult }
  | { type: "review_questions"; proposal_id: string; questions: ReviewQuestion[] }
  | { type: "doc_opened"; doc_id: string; section_id?: string | null } // F-244：open_bank_doc 打開文件，知識庫頁右邊跟著換
  | { type: "error"; message: string }
  | { type: "done"; status: "completed" | "awaiting_confirmation" | "error" };

export interface ChatItem {
  id: number;
  role: "user" | "assistant" | "error";
  text: string;
  citations?: Citation[];
}

/** F-31 核對卡的可編輯表格（extract_document）：理專改過的值在確認時送回後端 */
export type EditableRow = Record<string, string | number | null>;
export interface CardEditable {
  kind: string;
  columns: string[];
  rows: EditableRow[];
}

export interface PendingCard {
  action_id: string;
  title: string;
  fields: CardField[];
  editable?: CardEditable;
  notice?: string;
}
