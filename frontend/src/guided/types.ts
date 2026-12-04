// F-284 引導式工作頁狀態格式（README 23.4／變更文件 8.1）。和 backend/app/guided/types.py 是同一份，改一邊要改另一邊。
// 鐵律 34：這份狀態沒有工具英文名、參數、JSON。

export type ModuleId = "wealth" | "credit" | "marketing" | "compliance" | "research" | "service_qa";
export type StepStatus = "current" | "done" | "stale" | "locked" | "stopped";
export type GuidedEvent = "next" | "back" | "goto" | "field" | "select" | "answer" | "accept" | "reject" | "submit" | "restart" | "accept_all";

/** 第 6.5 節白名單：前端只畫這些；其他類型不畫、console 記一筆 */
export const COMPONENT_TYPES = ["form", "choice", "lights", "cards", "slider", "calc_card", "checklist", "qa", "finding", "doc_preview"] as const;
export type ComponentType = (typeof COMPONENT_TYPES)[number];

// eslint-disable-next-line @typescript-eslint/no-explicit-any
export interface Component { type: string; id: string; data: any }
export interface Basis { code?: string; title?: string; doc_id?: string; highlight?: string }
export interface StopAction { label: string; event: GuidedEvent; value: Record<string, unknown> }

export interface Step {
  id: string;
  no: number;
  title: string;
  status: StepStatus;
  open: boolean;
  can_open: boolean;
  summary: string;
  stop_reason?: string | null;
  stop_actions: StopAction[];
  components: Component[];
  ai_did: string[];
  basis: Basis[];
  can_back: boolean;
  can_next: boolean;
  final: boolean;
  final_label: string;
  /** F-350：這一步上方顯示「全部採用建議」（送 accept_all） */
  bulk?: boolean;
  /** F-350：只在最後一步：未處理項目（block=true 的會擋送出） */
  todo?: TodoItem[];
}
export interface TodoItem { text: string; step: string; block: boolean }

export interface ProgressNode {
  stage: string;
  label: string;
  status: "todo" | "running" | "done";
  activity: string;
  eta_seconds?: number | null;
  done_at: string;
}

export interface ChatMsg { id: number; who: "agent" | "staff"; text: string; options: string[]; step_id: string }
export interface Focus { step_id: string; component_id: string; field: string }

export interface GuidedState {
  module: ModuleId;
  subject_id: string;
  title: string;
  at: string;
  stage: "drafting" | "submitted";
  steps: Step[];
  progress: ProgressNode[];
  chat: ChatMsg[];
  focus?: Focus | null;
  confirm?: { title: string; lines?: string[] } | null;
}

/** POST .../event、.../chat 的 NDJSON 一行 */
export type GuidedStreamEvent =
  | { type: "progress"; progress: ProgressNode[] }
  | { type: "state"; state: GuidedState }
  | { type: "error"; message: string }
  | { type: "done" };

export type Send = (event: GuidedEvent, value?: Record<string, unknown>) => void;
