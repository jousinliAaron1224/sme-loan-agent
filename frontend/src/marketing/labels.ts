// 流程 D 畫面用的中文標籤與格式（字少：chip、數字、一句話）
import { TOOL_LABELS } from "../components/StepsPanel";
import type { Channel, CondOp, LeadStatus, MkComplianceStatus, Objective, SegmentCondition, StepKey } from "./types";

// 步驟面板認得流程 D 的工具（只加，不改既有標籤）
Object.assign(TOOL_LABELS, {
  get_campaign: "讀活動",
  suggest_opportunities: "找商機",
  build_segment: "建客群",
  screen_audience: "篩名單",
  estimate_campaign: "預估成效",
  write_plan_section: "寫企劃書段落",
  draft_copy: "寫文案＋預檢",
  submit_copy_to_compliance: "送法遵檢核",
  submit_plan_for_approval: "送主管核准",
  dispatch_leads: "派發名單",
});

export const STEPS: { key: StepKey; no: string; label: string }[] = [
  { key: "goal", no: "①", label: "目標" },
  { key: "segment", no: "②", label: "客群" },
  { key: "audience", no: "③", label: "名單" },
  { key: "copy", no: "④", label: "文案" },
  { key: "launch", no: "⑤", label: "落地" },
];

/** 「AI 產生企劃」進度 1～7 → 中欄步驟條亮到哪一格 */
export const PROGRESS_STEP: Record<number, StepKey> = { 1: "goal", 2: "segment", 3: "audience", 4: "audience", 5: "audience", 6: "copy", 7: "copy" };

export const CHANNEL_LABEL: Record<Channel, string> = { advisor_script: "理專話術", line: "LINE", sms: "簡訊", edm: "EDM" };
export const CHANNEL_ORDER: Channel[] = ["advisor_script", "line", "sms", "edm"];

export const OBJECTIVES: { value: Objective; label: string }[] = [
  { value: "reallocate", label: "轉配置" },
  { value: "kyc_update", label: "邀約更新 KYC" },
  { value: "checkup", label: "健診" },
  { value: "new_product", label: "新商品" },
  { value: "reactivate", label: "喚醒沉睡客戶" },
];

export const COMPLIANCE_TONE: Record<MkComplianceStatus, "muted" | "warn" | "ok" | "block"> = {
  none: "muted",
  reviewing: "warn",
  approve: "ok",
  conditional: "ok",
  reject: "block",
};

export const LEAD_STATUS: { value: LeadStatus; label: string }[] = [
  { value: "contacted", label: "已聯繫" },
  { value: "interested", label: "有興趣" },
  { value: "declined", label: "不需要" },
];

/** 加條件的選單（欄位、預設運算子與值） */
export const FIELD_DEFS: { field: string; label: string; op: CondOp; value: SegmentCondition["value"]; hint: string }[] = [
  { field: "age", label: "年齡", op: "between", value: [35, 64], hint: "35,64" },
  { field: "td_maturity_month", label: "定存到期月", op: "in", value: ["2027-01", "2027-02"], hint: "2027-01,2027-02" },
  { field: "cash_ratio", label: "現金比例", op: ">", value: 0.4, hint: "0.4" },
  { field: "aum", label: "資產", op: ">=", value: 1000000, hint: "1000000" },
  { field: "risk_profile", label: "風險屬性", op: "in", value: ["穩健"], hint: "保守,穩健" },
  { field: "segment", label: "示範客群", op: "in", value: ["SG05"], hint: "SG05,SG07" },
  { field: "holdings", label: "持有商品類別", op: "in", value: ["deposit"], hint: "deposit,bond_fund" },
];

const OP_TEXT: Record<CondOp, string> = { between: "", ">": ">", ">=": "≥", "<": "<", "<=": "≤", "=": "＝", in: "", not_in: "不含" };

/** chip 文字：後端有給 label 就用；沒有就自己組 */
export function condLabel(c: SegmentCondition): string {
  if (c.label) return c.label;
  const name = FIELD_DEFS.find((f) => f.field === c.field)?.label ?? c.field;
  const v = c.value;
  if (c.op === "between" && Array.isArray(v)) return `${name} ${v[0]}～${v[1]}`;
  if (Array.isArray(v)) return `${name} ${OP_TEXT[c.op]}${v.join("、")}`;
  if (c.field === "cash_ratio" && typeof v === "number") return `${name} ${OP_TEXT[c.op]} ${Math.round(v * 100)}%`;
  if (c.field === "aum" && typeof v === "number") return `${name} ${OP_TEXT[c.op]} ${wan(v)}`;
  return `${name} ${OP_TEXT[c.op]} ${v}`;
}

/** 輸入框文字 → 條件值（逗號分隔＝陣列；數字轉數字） */
export function parseValue(op: CondOp, text: string): SegmentCondition["value"] {
  const parts = text.split(/[,，、~～]/).map((s) => s.trim()).filter(Boolean);
  const conv = (s: string) => (/^-?\d+(\.\d+)?$/.test(s) ? Number(s) : s);
  if (op === "between" || op === "in" || op === "not_in") return parts.map(conv);
  return conv(parts[0] ?? "");
}

export const valueText = (v: SegmentCondition["value"]) => (Array.isArray(v) ? v.join(",") : String(v));

export const num = (n: number) => n.toLocaleString("zh-TW");
/** 金額：≥ 1 萬用「萬」 */
export function wan(n: number): string {
  if (Math.abs(n) < 10000) return `${num(n)} 元`;
  const w = n / 10000;
  return `${w.toLocaleString("zh-TW", { maximumFractionDigits: w >= 100 ? 0 : 1 })} 萬`;
}
export const pct = (r: number) => `${(r * 100).toLocaleString("zh-TW", { maximumFractionDigits: 1 })}%`;
