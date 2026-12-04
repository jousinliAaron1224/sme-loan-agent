// 流程 C 介面約定（README 第 15 節）：欄位名跟 backend/app/compliance/types.py 的 public() 一致。子代理只能「加」。

export type Severity = "BLOCK" | "WARN" | "INFO";
export type Conclusion = "approve" | "conditional" | "reject";
export type Decision = "pending" | "accept" | "edit" | "reject";
export type Coverage = "covered" | "partial" | "missing";
export type CaseStatus = "pending" | "ai_done" | "awaiting_sign" | "signed";

export interface CpVersion {
  no: number;
  source: "upload" | "paste" | "revise" | "sample";
  pages: string[];
  created_at: string;
  note: string;
  file_id: string | null;
}

export interface CpFinding {
  finding_id: string;
  source: "rule" | "ai" | "rule+ai";
  severity: Severity;
  page: number;
  quote: string;
  message: string;
  basis: string[];
  rule_id: string | null;
  category: string | null;
  explanation: string;
  suggestion: string;
  recheck: { status?: "ok" | "fail"; rules?: string[] };
  decision: Decision;
  decision_text: string;
  reason: string;
  version: number;
}

export interface CpOpinion {
  suggested: Conclusion | null;
  chosen: Conclusion | null;
  comment: string;
  summary: string;
  block_count: number;
  warn_count: number;
  reviewer: string;
  signed_by: string;
  signed_at: string;
  suggested_label: string;
  chosen_label: string;
}

export interface ReviewCase {
  case_id: string;
  title: string;
  doc_type: string;
  submitter_dept: string;
  purpose: string;
  submitted_on: string;
  file: string;
  file_kind: "pdf" | "image" | "text";
  status: CaseStatus;
  source_workflow: string;
  doc_type_by: "rule" | "ai" | "manual";
  products: string[];
  versions: CpVersion[];
  findings: CpFinding[];
  unverified: { quote: string; explanation: string; error: string }[];
  warnings_check: { text: string; ok: boolean; rule_id: string }[];
  product_check: { product_id: string; field: string; doc_value: string; shelf_value: string; ok: boolean }[];
  opinion: CpOpinion;
  locked: boolean;
  session_id: string;
  version_no: number;
  block_count: number;
  warn_count: number;
  handled: number;
}

export interface Obligation {
  ob_id: string;
  reg_id: string;
  article: string;
  quote: string;
  summary: string;
  candidates: string[];
  policy_refs: string[];
  coverage: Coverage | null;
  reason: string;
  owner_dept: string;
  amendment: { original?: string; proposed?: string; added?: string };
  edited_by_human: boolean;
}

export interface RegUpdate {
  reg_id: string;
  source: string;
  title: string;
  date: string;
  full_text: string;
  url: string;
  is_mock: boolean;
  status: "new" | "analyzed" | "noticed";
  impact: "高" | "中" | "低" | null;
  obligations: Obligation[];
  affected_products: { product_id: string; name: string; reason: string }[];
  summary: string;
  session_id: string;
  coverage_stats: Record<Coverage, number>;
}

export interface Notice {
  notice_id: string;
  reg_id: string;
  title: string;
  created_at: string;
  officer: string;
  signed_by: string;
  items: { dept: string; due: string; ob_ids: string[] }[];
}

export interface VersionDiff {
  from: number;
  to: number;
  pages: { page: number; ops: { op: "equal" | "insert" | "delete" | "replace"; a: string; b: string }[] }[];
}

/** 串流事件（跟 /api/chat 同一條 NDJSON；其他事件型別照舊 AgentEvent） */
export type ComplianceEvent =
  | { type: "review_progress"; step: number; label: string; done: boolean }
  | { type: "finding_added"; finding: CpFinding }
  | { type: "finding_updated"; finding: CpFinding }
  | { type: "opinion_updated"; case: ReviewCase }
  | { type: "obligations_updated"; reg: RegUpdate }
  | { type: "coverage_updated"; reg: RegUpdate };
