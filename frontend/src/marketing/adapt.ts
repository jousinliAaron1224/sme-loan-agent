// 後端回應 → 畫面用的型別（types.ts）。後端 D1（backend/app/marketing/types.py）與 D2（api_marketing.py）欄位還在對齊，
// 這裡兩種寫法都收（title/name、product_ids/product_id、screen/funnel、passed/status、not_needed/declined…），畫面元件只認 types.ts。
/* eslint-disable @typescript-eslint/no-explicit-any */
import type {
  AdvisorCount,
  AudienceRow,
  Campaign,
  CampaignStatus,
  CampaignSummary,
  Channel,
  CopyCheck,
  Estimate,
  EstimateLine,
  ExcludedRow,
  Funnel,
  LeadStatus,
  LeadTask,
  MkApproval,
  MkCompliance,
  MkComplianceStatus,
  MkCopy,
  MkDispatch,
  MkEvent,
  Objective,
  Opportunity,
  PlanSection,
  ProgressItem,
  Segment,
} from "./types";

type Raw = any;

const ADVISOR_NAME: Record<string, string> = { A001: "周理專" };
const advName = (id: string, name?: string) => name ?? ADVISOR_NAME[id] ?? id;
const OBJ_LABEL: Record<string, string> = { reallocate: "轉配置", kyc_update: "邀約更新 KYC", checkup: "健診", new_product: "新商品", reactivate: "喚醒沉睡客戶" };
const CP_LABEL: Record<string, string> = { none: "未送", reviewing: "審查中", approve: "同意", conditional: "修改後同意", reject: "不同意" };
const AP_LABEL: Record<string, string> = { none: "未送", pending: "待核准", approved: "已核准", rejected: "退回" };
const STATUS_MAP: Record<string, CampaignStatus> = { pending_compliance: "compliance", pending_approval: "approval" };
const PROGRESS_LABELS = ["讀目標與商品", "建客群", "篩名單", "預估成效", "寫企劃書", "寫文案", "完成"];
/** 不剔除人、只限通路或排隊的規則 */
const LIMIT_RULES = new Set(["R-MK04", "R-MK06"]);
const QUEUE_RULES = new Set(["R-MK09"]);

const arr = (x: Raw): Raw[] => (Array.isArray(x) ? x : []);
/** {A001: 38} 或 [{advisor_id, count}] → Map */
function countMap(x: Raw): Record<string, number> {
  if (!x) return {};
  if (Array.isArray(x)) return Object.fromEntries(x.map((r: Raw) => [r.advisor_id, Number(r.count ?? r.leads ?? 0)]));
  return Object.fromEntries(Object.entries(x).map(([k, v]) => [k, Number(v)]));
}

export function adaptSegment(s: Raw): Segment | null {
  if (!s) return null;
  const conditions = arr(s.conditions);
  if (!conditions.length && !s.count) return null;
  const p = s.profile ?? {};
  const b = (x: Raw) => arr(x).map((r: Raw) => ({ label: String(r.label ?? r.key), count: Number(r.count ?? 0) }));
  return { conditions, count: Number(s.count ?? 0), profile: { age: b(p.age), aum: b(p.aum), risk: b(p.risk ?? p.risk_profile) } };
}

function adaptExcluded(r: Raw): ExcludedRow {
  return {
    customer_id: r.customer_id,
    masked_name: r.masked_name ?? r.name ?? r.customer_id,
    advisor_name: advName(r.advisor_id, r.advisor_name),
    rule_id: r.rule_id,
    reason: r.reason ?? "",
    can_add_back: !!r.can_add_back,
  };
}

function adaptLead(r: Raw): AudienceRow {
  const reason = r.reason ?? r.added_back?.reason ?? "";
  return {
    customer_id: r.customer_id,
    masked_name: r.masked_name ?? r.name ?? r.customer_id,
    segment: r.segment ?? "",
    segment_name: r.segment_name ?? r.segment ?? "",
    advisor_id: r.advisor_id ?? "",
    advisor_name: advName(r.advisor_id, r.advisor_name),
    channels: arr(r.channels).map((c: string) => (c === "advisor" ? "advisor_script" : c)) as Channel[],
    flags: arr(r.flags ?? r.restrictions),
    added_back: r.added_back ? { reason } : null,
  };
}

/** screen（D2）或 funnel（D1）→ 漏斗＋名單＋排除清單 */
export function adaptScreen(s: Raw): { funnel: Funnel; audience: AudienceRow[]; excluded: ExcludedRow[]; kyc_renew: ExcludedRow[] } | null {
  if (!s) return null;
  const steps = arr(Array.isArray(s.funnel) ? s.funnel : s.steps);
  const leads = arr(Array.isArray(s.final) ? s.final : s.leads);
  const matched = Number(s.start ?? s.matched ?? steps.find((x: Raw) => !x.rule_id)?.remaining ?? 0);
  const final = Number(s.final_count ?? (typeof s.final === "number" ? s.final : leads.length));
  const byQ = countMap(s.by_advisor_queued);
  const byA = countMap(s.by_advisor);
  const queuedTotal = typeof s.queued === "number" ? s.queued : arr(s.queued).length || Object.values(byQ).reduce((a, b) => a + b, 0);
  const ids = Array.from(new Set([...Object.keys(byA), ...Object.keys(byQ)])).sort();
  const by_advisor: AdvisorCount[] = ids.map((id) => ({ advisor_id: id, advisor_name: advName(id), count: (byA[id] ?? 0) + (byQ[id] ?? 0), queued: byQ[id] ?? 0 }));
  const cut = steps.filter((x: Raw) => x.rule_id && !LIMIT_RULES.has(x.rule_id) && !QUEUE_RULES.has(x.rule_id) && (x.kind ?? "exclude") === "exclude");
  const funnel: Funnel = {
    matched,
    layers: cut.map((x: Raw) => ({ rule_id: x.rule_id, label: x.label, removed: Number(x.removed), remaining: Number(x.remaining), note: x.note })),
    final,
    by_advisor,
    channel_limits: steps
      .filter((x: Raw) => LIMIT_RULES.has(x.rule_id) || x.kind === "restrict")
      .map((x: Raw) => ({ rule_id: x.rule_id, label: x.label, count: Number(x.removed) })),
    queued: queuedTotal,
  };
  return { funnel, audience: leads.map(adaptLead), excluded: arr(s.excluded).map(adaptExcluded), kyc_renew: arr(s.kyc_update ?? s.kyc_renew).map(adaptExcluded) };
}

const EST_KEYS: [string, string, string][] = [
  ["reach", "觸及", "人"],
  ["responses", "預估回應", "人"],
  ["conversions", "預估轉換", "人"],
  ["new_assets", "預估新增資產", "元"],
  ["cost", "預估成本", "元"],
  ["fee_revenue", "預估手續費收入", "元"],
  ["roi", "預估投報", "%"],
];

export function adaptEstimate(e: Raw): Estimate | null {
  if (!e) return null;
  const v: Raw = { ...e, new_assets: e.new_assets ?? e.new_aum, fee_revenue: e.fee_revenue ?? e.revenue };
  const explain = e.explain ?? {};
  const lines: EstimateLine[] = Array.isArray(e.lines)
    ? e.lines
    : EST_KEYS.filter(([k]) => v[k] != null).map(([k, label, unit]) => ({ key: k, label, value: Number(v[k]), unit, how: String(explain[k] ?? explain[k === "new_assets" ? "new_aum" : k] ?? "") }));
  return {
    reach: Number(e.reach ?? 0),
    response_rate: Number(e.response_rate ?? 0),
    responses: Number(e.responses ?? 0),
    conversion_rate: Number(e.conversion_rate ?? 0),
    conversions: Number(e.conversions ?? 0),
    new_aum: Number(v.new_assets ?? 0),
    cost: Number(e.cost ?? 0),
    revenue: Number(v.fee_revenue ?? 0),
    roi: Number(e.roi ?? 0),
    low_sample: !!e.low_sample,
    sample_size: Number(e.sample_size ?? 0),
    lines,
  };
}

const BY: Record<string, "agent" | "user" | "compliance"> = { ai: "agent", agent: "agent", human: "user", user: "user", compliance: "compliance" };

function adaptChecks(c: Raw): CopyCheck[] {
  const list = arr(c.checks ?? c.check?.results ?? c.results);
  return list
    .filter((r: Raw) => (r.status ?? "fail") !== "pass")
    .map((r: Raw) => ({
      rule_id: r.rule_id,
      severity: r.severity ?? "WARN",
      message: r.message ?? r.title ?? "",
      quote: r.quote ?? r.evidence?.quote ?? r.evidence?.text ?? (Array.isArray(r.evidence?.hits) ? r.evidence.hits.join("、") : undefined),
      suggestion: r.suggestion,
    }));
}

function copyStatus(c: Raw, checks: CopyCheck[]): MkCopy["status"] {
  if (c.status === "pass" || c.status === "warn" || c.status === "block") return c.status;
  const blocks = c.block_count ?? c.check?.block_count ?? checks.filter((k) => k.severity === "BLOCK").length;
  if (c.passed === false || c.check?.ok === false || blocks > 0) return "block";
  return checks.length ? "warn" : "pass";
}

export function adaptCopy(c: Raw, channel?: string): MkCopy {
  const checks = adaptChecks(c);
  const status = copyStatus(c, checks);
  const ch = (channel ?? c.channel) === "advisor" ? "advisor_script" : ((channel ?? c.channel) as Channel);
  const hist = arr(c.history).map((h: Raw, i: number) => {
    const hc = adaptChecks(h);
    return { version: Number(h.version ?? i + 1), text: h.text ?? "", by: BY[h.by] ?? "agent", status: copyStatus(h, hc), checks: hc, at: h.at ?? h.updated_at ?? "" };
  });
  const version = Number(c.version ?? 1);
  const current = { version, text: c.text ?? "", by: BY[c.by] ?? "agent", status, checks, at: c.updated_at ?? "" };
  const history = hist.some((h) => h.version === version) ? hist : [...hist, current];
  return {
    channel: ch,
    text: c.text ?? "",
    version,
    status,
    checks,
    char_count: Number(c.chars ?? c.check?.length ?? (c.text ?? "").length),
    history,
    revised_by_compliance: c.by === "compliance" || history.some((h) => h.by === "compliance"),
  };
}

function adaptCopies(x: Raw): MkCopy[] {
  if (Array.isArray(x)) return x.map((c) => adaptCopy(c));
  return Object.entries(x ?? {}).map(([ch, c]) => adaptCopy(c, ch));
}

function adaptCompliance(raw: Raw): MkCompliance {
  const d = raw.compliance_detail ?? (typeof raw.compliance === "object" ? raw.compliance : null) ?? {};
  const status = (d.status ?? (typeof raw.compliance === "string" ? raw.compliance : null) ?? raw.compliance_status ?? "none") as MkComplianceStatus;
  return {
    case_id: d.case_id ?? null,
    status,
    status_label: d.status_label ?? d.label ?? CP_LABEL[status] ?? status,
    submitted_at: d.submitted_at,
    decided_at: d.decided_at,
    revisions: arr(d.revisions).map((r: Raw) => ({ ...r, channel: r.channel === "advisor" ? "advisor_script" : r.channel })),
  };
}

function adaptApproval(raw: Raw): MkApproval {
  const a = typeof raw.approval === "object" && raw.approval ? raw.approval : {};
  const status = a.status ?? raw.approval_status ?? "none";
  return { status, status_label: a.status_label ?? AP_LABEL[status] ?? status, by: a.by, at: a.at };
}

function adaptDispatch(raw: Raw): MkDispatch | null {
  const d = raw.dispatch;
  if (!d || typeof d !== "object" || (!d.at && !d.dispatched_at)) return null;
  const byA = countMap(d.by_advisor);
  const tp = raw.task_progress ?? d.progress ?? {};
  const perAdv = (id: string) => (tp[id] && typeof tp[id] === "object" ? tp[id] : null);
  const per_advisor = Object.keys(byA)
    .sort()
    .map((id) => {
      const p = perAdv(id) ?? {};
      const declined = Number(p.declined ?? p.not_needed ?? 0);
      const interested = Number(p.interested ?? 0);
      const contacted = Number(p.contacted ?? 0) + interested + declined;
      return { advisor_id: id, advisor_name: advName(id), leads: byA[id], contacted, interested, declined };
    });
  const flat = Object.values(tp).every((v) => typeof v === "number");
  const overall = flat
    ? {
        todo: Number(tp.todo ?? 0),
        interested: Number(tp.interested ?? 0),
        declined: Number(tp.declined ?? tp.not_needed ?? 0),
        contacted: Number(tp.contacted ?? 0) + Number(tp.interested ?? 0) + Number(tp.declined ?? tp.not_needed ?? 0),
      }
    : undefined;
  return {
    dispatched_at: d.dispatched_at ?? d.at,
    by: d.by ?? "",
    total: Number(d.task_count ?? d.total ?? Object.values(byA).reduce((a, b) => a + b, 0)),
    queued: Number(d.queued ?? 0),
    per_advisor,
    overall,
  };
}

function adaptProgress(p: Raw): ProgressItem[] {
  const list = arr(p);
  if (!list.length) return PROGRESS_LABELS.map((label, i) => ({ no: i + 1, label, state: "todo" }));
  return list.map((x: Raw, i: number) => ({ no: Number(x.no ?? x.step ?? i + 1), label: x.label ?? PROGRESS_LABELS[i] ?? "", state: x.state ?? x.status ?? "todo" }));
}

function adaptPlan(p: Raw): PlanSection[] {
  return arr(p)
    .filter((s: Raw) => s.section_id !== "cover")
    .map((s: Raw) => ({ section_id: s.section_id === "audience" ? "segment" : s.section_id, title: s.title, text: s.text ?? "", by: s.by === "ai" ? "agent" : s.by ?? (s.writable ? "agent" : "program") }));
}

export function adaptCampaign(raw: Raw): Campaign {
  const objective = (raw.objective ?? raw.purpose ?? "reallocate") as Objective;
  const productId = raw.product_id ?? arr(raw.product_ids)[0] ?? "";
  const screen = adaptScreen(raw.screen ?? raw.funnel);
  return {
    campaign_id: raw.campaign_id,
    name: raw.name ?? raw.title ?? raw.campaign_id,
    status: STATUS_MAP[raw.status] ?? raw.status,
    status_label: raw.status_label ?? raw.status,
    owner_name: raw.owner_name ?? raw.owner ?? "",
    created_at: raw.created_at ?? "",
    updated_at: raw.updated_at ?? "",
    opportunity_id: raw.opportunity_id ?? null,
    goal: {
      product_id: productId,
      product_name: raw.product_name ?? productId,
      product_rr: Number(raw.product_rr ?? 0),
      objective,
      objective_label: raw.objective_label ?? raw.purpose_label ?? OBJ_LABEL[objective] ?? objective,
      budget: Number(raw.budget ?? 0),
      start: raw.period_start ?? "",
      end: raw.period_end ?? "",
    },
    segment: adaptSegment(raw.segment),
    funnel: screen?.funnel ?? null,
    audience: screen?.audience ?? [],
    excluded: screen?.excluded ?? [],
    kyc_renew: screen?.kyc_renew ?? [],
    estimate: adaptEstimate(raw.estimate),
    copies: adaptCopies(raw.copies),
    plan: adaptPlan(raw.plan),
    compliance: adaptCompliance(raw),
    approval: adaptApproval(raw),
    dispatch: adaptDispatch(raw),
    pending_actions: arr(raw.pending_actions).map((a: Raw) => ({ action_id: a.action_id, tool: a.tool, card: a.card })),
    progress: adaptProgress(raw.progress),
    session_id: raw.session_id ?? "",
  };
}

export function adaptSummary(raw: Raw): CampaignSummary {
  const cp = typeof raw.compliance === "object" && raw.compliance ? raw.compliance.status : raw.compliance ?? raw.compliance_status;
  return {
    campaign_id: raw.campaign_id,
    name: raw.name ?? raw.title ?? raw.campaign_id,
    status: STATUS_MAP[raw.status] ?? raw.status,
    status_label: raw.status_label ?? raw.status,
    audience_count: raw.audience_count ?? raw.final ?? null,
    compliance_status: (cp ?? "none") as MkComplianceStatus,
    updated_at: raw.updated_at ?? "",
  };
}

export function adaptOpportunity(raw: Raw): Opportunity {
  return {
    opportunity_id: raw.opportunity_id ?? raw.op_id,
    title: raw.title,
    count: Number(raw.count ?? 0),
    why: raw.why ?? raw.reason ?? "",
    objective: raw.objective ?? raw.purpose ?? "reallocate",
    product_ids: arr(raw.product_ids ?? (raw.product_id ? [raw.product_id] : [])),
    product_names: arr(raw.product_names),
    conditions: arr(raw.conditions),
  };
}

export function adaptTask(raw: Raw): LeadTask {
  const status = (raw.status === "not_needed" ? "declined" : raw.status) as LeadStatus;
  return {
    task_id: raw.task_id,
    campaign_id: raw.campaign_id,
    campaign_name: raw.campaign_name ?? raw.campaign_title ?? raw.campaign_id,
    tag: raw.tag ?? "",
    customer_id: raw.customer_id,
    customer_name: raw.customer_name ?? raw.customer_id,
    advisor_id: raw.advisor_id ?? "",
    status,
    opt_out: !!raw.opt_out,
    due: raw.due ?? "",
    updated_at: raw.updated_at ?? "",
  };
}

/** 串流事件：流程 D 的五種事件 payload 轉成畫面型別；session 行與其他事件原樣傳 */
export function adaptEvent(e: Raw): MkEvent | null {
  switch (e?.type) {
    case "session":
      return null;
    case "segment_updated": {
      const segment = adaptSegment(e.segment);
      return segment ? { type: "segment_updated", campaign_id: e.campaign_id, segment } : null;
    }
    case "funnel_updated": {
      const s = adaptScreen(e.screen ?? e.funnel ?? e);
      return s ? { type: "funnel_updated", campaign_id: e.campaign_id, funnel: s.funnel, audience: s.audience, excluded: s.excluded, kyc_renew: s.kyc_renew } : null;
    }
    case "estimate_updated": {
      const estimate = adaptEstimate(e.estimate);
      return estimate ? { type: "estimate_updated", campaign_id: e.campaign_id, estimate } : null;
    }
    case "copy_checked": {
      const copy = adaptCopy(e.copy ?? e, e.channel ?? e.copy?.channel);
      return { type: "copy_checked", campaign_id: e.campaign_id, copy, passed: e.passed ?? copy.status !== "block" };
    }
    case "campaign_progress":
      return { type: "campaign_progress", campaign_id: e.campaign_id, no: Number(e.no ?? e.step), label: e.label ?? "", state: e.state ?? e.status ?? "running" };
    case "campaign_updated":
      return { type: "campaign_updated", campaign: adaptCampaign(e.campaign) };
    default:
      return e as MkEvent;
  }
}
