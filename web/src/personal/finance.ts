import { call } from "../business/api";

export interface Scope { account_id: string; start: string; end: string }
export interface Account { account_id: string; type: string; last_four: string; currency: string; balance: number; as_of: string }
export interface Transaction {
  txn_id: string; date: string; account_id: string; description: string; amount: number;
  category: string | null; kind: string; spending: number; excluded: string; one_off: boolean; subscription: boolean;
}
export interface Recurring {
  id: string; name: string; kind: string; category: string | null; subscription: boolean;
  known: boolean; last_date: string; monthly_amount: number; transactions: Transaction[];
}
export interface Totals { income: number; spending: number; living: number; debt: number; net: number }
export interface Category { name: string; amount: number }
export interface Ledger {
  customer: string; source: string; as_of: string; period_start: string;
  scope: Scope; accounts: Account[]; categories: Category[]; totals: Totals;
  days: { date: string; spending: number; transactions: Transaction[] }[];
  recurring: Recurring[]; fixed_monthly: number; subscription_monthly: number;
}
export interface Goal { target: number; saved: number; months: number }
export interface GoalResult {
  required_monthly: number; available_monthly: number; monthly_gap: number;
  deadline: string; months: number | null; eta: string | null;
}
export interface Plan { include_one_off: boolean; goal: Goal | null; reductions: Record<string, number> }
export interface Option { id: string; name: string; kind: string; cap: number }
export interface Checkup {
  scope: Scope; account: string; categories: Category[]; plan: Plan; options: Option[];
  actual: (Totals & { source: string; scope: Scope }) | null;
  one_off_transactions: Transaction[];
  forecast: {
    period_start: string; month_end: string; incurred: number; unpaid_fixed: number; remaining_variable: number;
    spending: number; income: number; net: number; remaining_days: number; daily_average: number; sample_days: number;
    daily_spending: number; one_off: number;
    unpaid: { id: string; name: string; amount: number; due: string; last_date: string }[];
  };
  savings: { amount: number; spending: number; net: number; applied: { id: string; requested: number; applied: number }[] };
  goals: { current: GoalResult | null; adjusted: GoalResult | null };
}
export interface Review {
  suggestions: { txn_id: string; category: string; question: string }[];
  possible: Recurring[];
  text: string;
}
export interface LedgerFocus { section: "subscriptions" | "transactions"; category?: string; txn_id?: string }
export interface SubscriptionDetails { rows: Recurring[]; monthly_total: number; period_total: number }
export interface FinanceReply {
  text: string;
  focus?: LedgerFocus;
  review?: Review;
  selected?: string[];
  subscriptions?: SubscriptionDetails;
  preview?: Checkup;
}

const BASE = "/personal-finance";
export const MONEY = new Intl.NumberFormat("zh-TW", { maximumFractionDigits: 2 });
export const money = (value: number) => `${MONEY.format(value)} 元`;

export function scopeFrom(params: Record<string, string>): Scope {
  return { account_id: params.account_id ?? "", start: params.start ?? "", end: params.end ?? "" };
}

function query(scope: Scope, extra = {}) {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries({ ...scope, ...extra })) {
    if (value) params.set(key, value);
  }
  const result = params.toString();
  return result ? `?${result}` : "";
}

export function selectionsFrom(value: string | undefined): string[] {
  if (!value) return [];
  try {
    const items: unknown = JSON.parse(value);
    return Array.isArray(items) ? items.filter((item): item is string => typeof item === "string").slice(0, 20) : [];
  } catch {
    return [];
  }
}

export const personalHref = (page: "accounts" | "checkup" | "loan", scope: Scope, selected: string[] = []) =>
  `#/personal/${page}${query(scope, { selected: selected.length ? JSON.stringify(selected) : "" })}`;
export const fetchLedger = (scope: Scope, category = "") => call<Ledger>(`${BASE}/ledger${query(scope, { category })}`);
export const fetchCheckup = (scope: Scope) => call<Checkup>(`${BASE}/checkup${query(scope)}`);
export const savePlan = (scope: Scope, plan: Plan) => call<Checkup>(`${BASE}/checkup`, { scope, plan });
export const classify = (txn_id: string, category: string) => call<{ ok: boolean }>(`${BASE}/classify`, { txn_id, category, confirm: true });
export const review = (scope: Scope, page: "ledger" | "checkup") => call<Review>(`${BASE}/review`, { scope, page });
export const financeChat = (body: { scope: Scope; page: "ledger" | "checkup"; text: string; selected?: string[]; plan?: Plan; context?: LedgerFocus }) =>
  call<FinanceReply>(`${BASE}/chat`, body);
