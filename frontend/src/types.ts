export type Light = "red" | "yellow" | "green";
export type Range = [number, number];
export interface Estimate {
  code: string; amount: number; months: number; rate_range: Range; guarantee_ratio: number; guaranteed_amount: number;
  fee_range: Range; monthly_range: Range; interest_range: Range; total_cost_range: Range;
}
export interface Product {
  code: string; name: string; target: string; plain_summary: string; amount_max: number; tenor_months_max: number; rate_range: Range;
  guarantee: { required: boolean; ratio: number; fee_rate_range: Range }; conditions: string[];
  documents: { code: string; name: string; plain_name: string }[]; source: string;
}
export interface Recommend {
  code: string; name: string; plain_summary: string; amount_max: number; tenor_months_max: number; rate_range: Range;
  guarantee_required: boolean; guarantee_ratio: number; conditions: string[]; why: string[]; estimate: Estimate;
}
export interface DocItem {
  code: string; name: string; plain_name: string; where: string; group: string; prefill: boolean;
  status: "received" | "missing" | "expired"; reason: string; file: string | null; lack: string; todo: string;
}
export interface Checklist { items: DocItem[]; missing: number; expired: number; received: number; total: number; complete: boolean }
export interface Msg { id: number; who: "agent" | "owner" | "rm" | "user"; text: string; at: string; to?: string; view?: string; raw?: string; sources?: Source[] }
export interface Todo { id: number; code: string; kind: "doc" | "answer" | "amount"; title: string; where: string; choices: string[]; done: boolean; reply: string; file: string; rm_title?: string }
export interface Source { kind: string; ref: string; label: string }
export interface Confirm { action: string; title: string; lines: string[]; params: Record<string, unknown> }
export interface CustomerState {
  case_id: string; company: string; stage: string; stage_label: string; bar: { key: string; label: string; state: string }[];
  chat: Msg[]; handoff: boolean; rm_name: string;
  question: { key: string; text: string; options: { label: string; value: unknown }[] } | null;
  answers: { key: string; label: string }[]; recommend: Recommend[]; product: Product | null; terms: Estimate | null;
  amount: number; months: number; editable: boolean; checklist: Checklist | null; consent: boolean; todos: Todo[]; notice: boolean;
  check: null | {
    year: number; flows: { label: string; value: number; doc: string | null }[]; flow_light: Light;
    lights: { key: string; label: string; light: Light; reasons: string[]; sources: string[] }[];
    issues: { key: string; light: Light; title: string; advice: string; why: string; sources: string[] }[];
  };
}
export interface RmRow {
  case_id: string; company: string; stage: string; stage_label: string; industry: string; amount: number; product_code: string | null;
  lights: Record<Light, number> | null; handoff: boolean;
}
export interface RmCase {
  case_id: string; company: string; stage: string; stage_label: string; amount: number; months: number; product: Product | null;
  lights: Record<Light, number>; ready: boolean; basics: [string, string][]; checklist: Checklist | null;
  crossval: { title: string; a: string; b: string; diff: string; light: Light; causes: string[]; sources: string[] }[];
  fivep: { key: string; label: string; light: Light; score: number; items: { key: string; label: string; points: number; max: number; reason: string; source: string; light: Light }[] }[];
  need: [string, string][]; questions: { text: string; light: Light; why: string; sources: string[]; answer: string }[];
  todos: Todo[]; thread: Msg[]; chat: Msg[]; opinion: string; notice: boolean; guarantee: boolean;
  audit: { id: number; at: string; actor: string; action: string; basis: string }[]; can_decide: boolean;
}
export type Block =
  | { type: "fields"; heading: string; rows: [string, string][]; prefilled: boolean; sources: Source[] }
  | { type: "table"; heading: string; head: string[]; rows: string[][]; sources: Source[] }
  | { type: "text"; heading: string; text: string; sources: Source[] }
  | { type: "checks"; heading: string; items: { text: string; answer: string }[]; sources: Source[] }
  | { type: "blank"; heading: string; text: string; sources: Source[] };
export interface Form { bank: string; branch: string; title: string; case_no: string; date: string; blocks: Block[]; sign: string[]; ai: boolean }
