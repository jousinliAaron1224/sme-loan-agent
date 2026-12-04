// 流程 F 客服品質介面約定（README 第 18 節；變更文件第 5、7、8 節）。
// 正本是後端 backend/app/service_qa/types.py；前端先照變更文件定義，合併時以後端欄位為準對齊。子代理只能「加」。
import type { AgentEvent } from "../types";

export type QaRuleId = "R-QA01" | "R-QA02" | "R-QA03" | "R-QA04" | "R-QA05" | "R-QA06";
/** 客訴風險（程式依規則算，18.2） */
export type QaRisk = "高" | "中" | "低";
export type QaCallStatus = "pending" | "scored";
export type CoachingStatus = "none" | "draft" | "sent";
export type SentimentLabel = "POSITIVE" | "NEGATIVE" | "NEUTRAL" | "MIXED";

/** 逐字稿一段（格式同 B 的 transcript fixture，多一個 role；已遮罩） */
export interface QaSegment {
  seg_id: number;
  speaker: string;
  role: "客服" | "客戶";
  start: number;
  end: number;
  text: string;
}

/** 情緒（F-194，Comprehend；只標客戶的發言） */
export interface QaSentiment {
  service: string;
  mode: "aws" | "mock";
  /** negative＝Comprehend 的負面分數（0～1）；is_negative＝這段判為負面；value＝正面減負面（-1～1，畫曲線用） */
  points: { seg_id: number; start: number; label: SentimentLabel; negative: number; is_negative?: boolean; value?: number }[];
  negative_count?: number;
  /** aws 失敗改用示範結果時的說明 */
  fallback?: string;
}

/** 評分表一條規則的結果（run_scorecard，純程式；R-QA05 由 AI 判讀確認） */
export interface QaRuleResult {
  rule_id: QaRuleId;
  label: string;
  weight: number;
  score: number;
  passed: boolean;
  /** 重大缺失（R-QA02 沒通過） */
  major: boolean;
  /** 違規發生的時間（秒）；通過時為 null */
  time: number | null;
  quote: string;
  /** 一句話說明 */
  message: string;
  checked_by: "program" | "program+ai";
  // ── 後端多給的欄位（backend/app/service_qa/types.py）──
  /** pass｜fail｜suspect（R-QA05 程式觸發、待 AI 確認，不扣分）｜na（不適用，算通過） */
  status?: "pass" | "fail" | "suspect" | "na";
  time_label?: string;
  /** 觸發的詞（標色用） */
  phrase?: string;
  /** 相關段落（R-QA05 可能有好幾段） */
  seg_ids?: number[];
  /** R-QA05 由哪個 AI 發現確認 */
  confirmed_by?: string | null;
}

/** AI 判讀的發現（add_qa_finding；程式驗證過原句與時間點） */
export interface QaFinding {
  finding_id: string;
  category: string;
  rule_id: QaRuleId | null;
  time: number;
  quote: string;
  message: string;
  seg_id?: number;
  category_label?: string;
  time_label?: string;
  role?: "客服" | "客戶";
  /** score（確認 R-QA05）｜risk（未解決）｜none（只進輔導卡） */
  affects?: "score" | "risk" | "none";
}

/** 客訴風險（程式算：負面段數、關鍵詞、AI 判讀未解決） */
export interface QaRiskDetail {
  level: QaRisk;
  reasons: string[];
  negative_count: number;
  keywords: string[];
  unresolved: boolean;
  level_key?: "high" | "medium" | "low";
  /** 符合幾個條件（≥2 高、1 中、0 低） */
  conditions?: number;
}

/** 輔導卡一項：問題、原句與時間、建議說法、範例句 */
export interface CoachingItem {
  item_id: string;
  rule_id: QaRuleId | null;
  problem: string;
  quote: string;
  time: number | null;
  suggestion: string;
  example: string;
}

export interface Coaching {
  status: CoachingStatus;
  items: CoachingItem[];
  note: string;
  edited_by_human: boolean;
  sent_at: string | null;
  sent_by: string;
  updated_at?: string;
  drafted_by?: string;
}

/** 轉法遵（POST /api/compliance/reviews，source_workflow=service_qa） */
export interface QaEscalation {
  case_id: string;
  escalated_at: string;
  by: string;
  /** 流程 C 不在時是 CP-MOCK-…（mock=true） */
  mock?: boolean;
  title?: string;
  excerpt?: string;
}

/** 清單一列（GET /api/service-qa/calls 的 calls[]） */
export interface QaCallSummary {
  call_id: string;
  agent_id: string;
  agent_name: string;
  topic: string;
  started_at: string;
  /** 通話長度（秒） */
  duration: number;
  status: QaCallStatus;
  score: number | null;
  risk: QaRisk | null;
  failed_rules: QaRuleId[];
  needs_callback: boolean;
  has_misselling: boolean;
  coaching_status: CoachingStatus;
  escalation: QaEscalation | null;
  employee_no?: string;
  duration_label?: string;
  customer_name?: string;
  /** 有重大缺失（R-QA02） */
  major_fail?: boolean;
  finding_count?: number;
}

/** 批次摘要：平均分數、各項通過率、常見問題前三名、需回電清單 */
export interface QaBatchSummary {
  scored: number;
  total: number;
  avg_score: number | null;
  pass_rates: { rule_id: QaRuleId; label: string; passed: number; total: number }[];
  top_issues: { rule_id: QaRuleId; label: string; count: number }[];
  callbacks: { call_id: string; agent_name: string; topic: string; reasons: string[] }[];
  ran_at: string | null;
  risk_counts?: Record<QaRisk, number>;
  batch_status?: "idle" | "running" | "done";
}

/** GET /api/service-qa/calls */
export interface QaCallsResponse {
  calls: QaCallSummary[];
  summary: QaBatchSummary;
  /** 批次品檢與「問 AI」用的 session（還沒跑過可為空字串） */
  session_id: string;
  /** 評分表（規則、權重） */
  scorecard?: { rule_id: QaRuleId; label: string; item: string; weight: number; major: boolean; checked_by: string }[];
}

/** GET /api/service-qa/calls/{call_id} */
export interface QaCallDetail extends QaCallSummary {
  segments: QaSegment[];
  sentiment: QaSentiment | null;
  rules: QaRuleResult[];
  findings: QaFinding[];
  /** 驗不過的 AI 發現（原句不在逐字稿或時間對不上），只顯示不計 */
  unverified: { quote: string; message: string; error: string }[];
  risk_detail: QaRiskDetail | null;
  coaching: Coaching;
  session_id: string;
}

/** POST /api/service-qa/calls/{call_id}/escalate */
export interface QaEscalateResult {
  case_id: string;
  call: QaCallDetail;
  escalation?: QaEscalation;
}

/** 批次品檢每通的步驟（18.1） */
export type QaStep = "transcript" | "scorecard" | "sentiment" | "findings" | "score" | "coaching";

/** 串流事件（NDJSON；其他事件型別照舊 AgentEvent） */
export type ServiceQaEvent =
  | AgentEvent
  | { type: "qa_progress"; index: number; total: number; call_id: string; step: QaStep; label: string; done: boolean }
  | { type: "call_scored"; call: QaCallSummary; summary?: QaBatchSummary }
  | { type: "coaching_sent"; call_id: string; coaching: Coaching }
  | { type: "batch_start"; total: number; call_ids: string[] }
  | { type: "batch_done"; summary: QaBatchSummary }
  | { type: "finding_added"; call_id: string; finding: QaFinding };
// 批次品檢時 Agent 的事件（tool_call、tool_result…）多一個 qa_call（通話編號）。
