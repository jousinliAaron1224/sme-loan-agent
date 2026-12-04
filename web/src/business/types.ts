// 照抄自組員客戶端 repo（AI 金融夥伴）frontend/src/types.ts，來源 commit 7b59d45；改動見 web/src/business/CustomerApp.tsx 檔頭。
export type Light = "yellow" | "green";
export interface Fact { text: string; label: string; formula: string; evidence: string[] }
export type Facts = Record<string, Fact>;
export interface Source { title: string; code: string | null; image: string; ratio: number; fields: Record<string, { label: string; bbox: [number, number, number, number] }> }
export interface Msg { id: number; who: "agent" | "owner"; text: string; at: string; facts: Facts; step: string; options: string[] }
export interface Confirm { action: string; title: string; lines: string[]; params: Record<string, unknown> }
export interface Focus { panel: string; component: string; field: string }
export interface Question { key: string; question: string; choices: string[]; answer: string }
export interface Node {
  stage: string; label: string; status: "todo" | "running" | "done" | "blocked"; agent: string; activity: string; agents: { name: string; activity: string; progress: number }[];
  progress: number; eta: string; blocker: null | { text: string; label: string; panel: string; component: string; field: string }; done_at: string; kind: string; questions?: Question[];
}
export interface Component { type: string; id: string; bind: string | null; props: Record<string, unknown>; data: any }
export interface Panel { panel_id: string; title: string; open: boolean; components: Component[] }
export interface Step {
  panel_id: string; no: number; title: string; status: "current" | "done" | "stale" | "ready" | "locked"; open: boolean; can_open: boolean; summary: string;
  can_back: boolean; can_next: boolean; components: Component[];
  final?: boolean; final_label?: string; final_event?: string; // 最後一步的按鈕（企業開戶：確認預約）
}
export interface State {
  steps: Step[]; at: string; parked: { index: number; label: string }[];
  epoch: number; company: string; started: boolean; stage: string; module: string; module_id?: string; chat: Msg[]; panels: Panel[]; progress: Node[]; callback: string | null;
  slots: string[]; situation: string[]; facts: Facts; focus: Focus | null; open_callback: boolean;
  budget_source?: { source: string; account: string; scope: { start: string; end: string; account_id: string } } | null;
}
export interface DocItem {
  load_label?: string;
  code: string; name: string; plain_name: string; desc: string; where: string; group: string; prefill: boolean; status: "received" | "missing" | "expired"; got?: string; need?: string;
  file: string | null; todo: string; form: boolean; source: string[];
}
export type Block =
  | { type: "fields"; heading: string; rows: [string, string][] }
  | { type: "table"; heading: string; head: string[]; rows: string[][] }
  | { type: "notes"; heading: string; items: string[] };
export interface Form { bank: string; branch: string; title: string; case_no: string; date: string; blocks: Block[]; sign: string[]; office?: string[] }
