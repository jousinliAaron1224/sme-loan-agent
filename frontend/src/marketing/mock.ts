// 流程 D 假資料（網址 ?demo=1 才啟用）：後端還沒好時也能走完變更文件第 13 節 demo 腳本。
// 數字是示範用（漏斗 486 → 312，依變更文件第 10 節）；真正數字以後端產生器為準。狀態存 sessionStorage，重新整理不會掉。
import type {
  AudienceRow,
  Campaign,
  CampaignGoal,
  CampaignSummary,
  Channel,
  CopyCheck,
  Estimate,
  ExcludedRow,
  Funnel,
  LeadStatus,
  LeadTask,
  MkCopy,
  MkEvent,
  NewCampaignBody,
  Objective,
  Opportunity,
  PlanSection,
  ProductOption,
  ProgressItem,
  Segment,
  SegmentCondition,
} from "./types";

const STORE_KEY = "mk.mock.state.v1";
const sleep = (ms: number) => new Promise((r) => window.setTimeout(r, ms));
const now = () => new Date().toISOString().slice(0, 16).replace("T", " ");

export const OBJECTIVE_LABEL: Record<Objective, string> = {
  reallocate: "轉配置",
  kyc_update: "邀約更新 KYC",
  checkup: "健診",
  new_product: "新商品",
  reactivate: "喚醒沉睡客戶",
};

const PRODUCTS: ProductOption[] = [
  { product_id: "WP-004", name: "示範全球投資等級債券基金", rr: 2, type: "債券基金" },
  { product_id: "WP-003", name: "示範全球公債基金", rr: 2, type: "債券基金" },
  { product_id: "WP-011", name: "示範多重資產收益基金", rr: 3, type: "多重資產" },
  { product_id: "WP-016", name: "示範全球低波動股票基金", rr: 3, type: "股票基金" },
  { product_id: "WP-002", name: "示範美元貨幣市場基金", rr: 1, type: "貨幣市場" },
];

const ADVISORS = [
  { advisor_id: "A001", advisor_name: "周理專" },
  { advisor_id: "A002", advisor_name: "吳理專" },
  { advisor_id: "A003", advisor_name: "鄭理專" },
  { advisor_id: "A004", advisor_name: "黃理專" },
  { advisor_id: "A005", advisor_name: "劉理專" },
  { advisor_id: "A006", advisor_name: "葉理專" },
];
const MAX_LEADS = 40;

const BASE_CONDITIONS: SegmentCondition[] = [
  { field: "age", op: "between", value: [35, 64], label: "年齡 35～64" },
  { field: "td_maturity_month", op: "in", value: ["2027-01", "2027-02"], label: "定存 1～2 月到期" },
  { field: "cash_ratio", op: ">", value: 0.4, label: "現金比例 > 40%" },
];

const OPPORTUNITIES: Opportunity[] = [
  {
    opportunity_id: "OP-01", title: "定存到期轉配置", count: 486, objective: "reallocate",
    why: "1～2 月定存到期、現金比例超過 40% 的客戶 486 位",
    product_ids: ["WP-004"], product_names: ["示範全球投資等級債券基金"], conditions: BASE_CONDITIONS,
  },
  {
    opportunity_id: "OP-02", title: "KYC 即將到期", count: 73, objective: "kyc_update",
    why: "KYC 30 天內到期 73 位；只邀約更新，不推商品",
    product_ids: [], product_names: [], conditions: [{ field: "kyc_days_left", op: "<=", value: 30, label: "KYC 30 天內到期" }],
  },
  {
    opportunity_id: "OP-03", title: "配置偏離", count: 128, objective: "checkup",
    why: "單一資產類別超過 60% 的客戶 128 位，邀約健診",
    product_ids: [], product_names: [], conditions: [{ field: "max_asset_class_ratio", op: ">", value: 0.6, label: "單一資產 > 60%" }],
  },
  {
    opportunity_id: "OP-04", title: "新商品上架", count: 210, objective: "new_product",
    why: "示範全球低波動股票基金上架 90 天內，風險屬性適合的客戶 210 位",
    product_ids: ["WP-016"], product_names: ["示範全球低波動股票基金"], conditions: [{ field: "risk_profile", op: "in", value: ["穩健", "積極"], label: "風險屬性 穩健、積極" }],
  },
  {
    opportunity_id: "OP-05", title: "沉睡客戶", count: 95, objective: "checkup",
    why: "180 天沒有交易也沒有接觸的客戶 95 位",
    product_ids: [], product_names: [], conditions: [{ field: "idle_days", op: ">=", value: 180, label: "180 天無往來" }],
  },
];

// ---- 數字（依條件縮放，讓「改條件 → 重算」看得到變化）----
const BASE_LAYERS = [
  { rule_id: "R-MK01", label: "拒絕行銷", removed: 39 },
  { rule_id: "R-MK02", label: "風險屬性不適合", removed: 52 },
  { rule_id: "R-MK03", label: "KYC 過期", removed: 28, note: "另列「需先更新 KYC」清單" },
  { rule_id: "R-MK05", label: "近 30 天已行銷 2 次", removed: 55 },
];
const BASE_SPLIT = [38, 61, 55, 57, 49, 52]; // 依理專（合計 312）

function condFactor(c: SegmentCondition): number {
  const v = c.value;
  if (c.field === "age" && Array.isArray(v)) return Math.max(0.05, (Number(v[1]) - Number(v[0]) + 1) / 60);
  if (c.field === "cash_ratio") return Math.max(0.05, (1 - Number(v)) * 0.9);
  if (c.field === "td_maturity_month") return 0.2 * (Array.isArray(v) ? v.length : 1);
  if (c.field === "risk_profile") return 0.3 * (Array.isArray(v) ? v.length : 1);
  if (c.field === "segment") return 0.09 * (Array.isArray(v) ? v.length : 1);
  return 0.5;
}
const factorOf = (cs: SegmentCondition[]) => cs.reduce((f, c) => f * condFactor(c), 1);
const BASE_FACTOR = factorOf(BASE_CONDITIONS);
const countFor = (cs: SegmentCondition[]) => Math.min(1200, Math.max(12, Math.round((486 * factorOf(cs)) / BASE_FACTOR)));

function buildSegment(conditions: SegmentCondition[]): Segment {
  const n = countFor(conditions);
  const split = (parts: number[]) => {
    const total = parts.reduce((a, b) => a + b, 0);
    const out = parts.map((p) => Math.floor((n * p) / total));
    out[0] += n - out.reduce((a, b) => a + b, 0);
    return out;
  };
  const [a1, a2, a3] = split([28, 41, 31]);
  const [m1, m2, m3, m4] = split([22, 38, 27, 13]);
  const [r1, r2, r3] = split([34, 49, 17]);
  return {
    conditions,
    count: n,
    profile: {
      age: [{ label: "35～44", count: a1 }, { label: "45～54", count: a2 }, { label: "55～64", count: a3 }],
      aum: [{ label: "< 100 萬", count: m1 }, { label: "100～300 萬", count: m2 }, { label: "300～1,000 萬", count: m3 }, { label: "≥ 1,000 萬", count: m4 }],
      risk: [{ label: "保守", count: r1 }, { label: "穩健", count: r2 }, { label: "積極", count: r3 }],
    },
  };
}

function buildFunnel(matched: number): Funnel {
  const k = matched / 486;
  let remaining = matched;
  const layers = BASE_LAYERS.map((l) => {
    const removed = Math.min(remaining, Math.round(l.removed * k));
    remaining -= removed;
    return { ...l, remaining };
  });
  const final = remaining;
  const raw = BASE_SPLIT.map((s) => Math.floor((s * final) / 312));
  raw[1] += final - raw.reduce((a, b) => a + b, 0);
  const by_advisor = ADVISORS.map((a, i) => ({ ...a, count: raw[i], queued: Math.max(0, raw[i] - MAX_LEADS) }));
  return {
    matched,
    layers,
    final,
    by_advisor,
    channel_limits: [
      { rule_id: "R-MK04", label: "高齡限理專面談", count: Math.round(17 * k) },
      { rule_id: "R-MK06", label: "未同意行銷，限理專既有往來", count: Math.round(31 * k) },
    ],
    queued: by_advisor.reduce((a, b) => a + b.queued, 0),
  };
}

const SURNAMES = "王陳林李張黃吳劉蔡楊許鄭謝郭洪曾邱廖賴周";
const GIVEN = "民華明君玲芳宏志美偉淑雅俊惠珍豪婷文";
const SEGS = [
  ["SG03", "小資族・穩健"], ["SG05", "家庭理財・穩健"], ["SG07", "退休準備・保守"], ["SG02", "科技新貴・積極"],
] as const;
const CHANNELS: Channel[] = ["advisor_script", "line", "sms", "edm"];

function person(i: number) {
  return `${SURNAMES[(i * 7) % SURNAMES.length]}○${GIVEN[(i * 5) % GIVEN.length]}`;
}

function buildAudience(funnel: Funnel): AudienceRow[] {
  const rows: AudienceRow[] = [];
  const named: Record<string, string> = { W003: "林○華", W004: "廖○怡", W009: "李○傑" };
  Object.entries(named).forEach(([id, nm]) =>
    rows.push({ customer_id: id, masked_name: nm, segment: "SG05", segment_name: "家庭理財・穩健", advisor_id: "A001", advisor_name: "周理專", channels: CHANNELS, flags: [] }),
  );
  for (let i = 0; rows.length < Math.min(40, funnel.final); i++) {
    const adv = ADVISORS[i % ADVISORS.length];
    const seg = SEGS[i % SEGS.length];
    const limited = i % 9 === 4;
    rows.push({
      customer_id: `M${String(100 + i * 13).padStart(4, "0")}`,
      masked_name: person(i + 3),
      segment: seg[0],
      segment_name: seg[1],
      advisor_id: adv.advisor_id,
      advisor_name: adv.advisor_name,
      channels: limited ? ["advisor_script"] : i % 4 === 1 ? ["advisor_script", "line", "edm"] : CHANNELS,
      flags: limited ? [i % 2 ? "R-MK04" : "R-MK06"] : [],
    });
  }
  return rows;
}

function buildExcluded(funnel: Funnel): { excluded: ExcludedRow[]; kyc_renew: ExcludedRow[] } {
  const excluded: ExcludedRow[] = [];
  const reasons: Record<string, string> = {
    "R-MK01": "客戶表示拒絕行銷（個資法第 20 條）",
    "R-MK02": "KYC 可承受 RR 低於商品 RR2",
    "R-MK03": "KYC 已過期",
    "R-MK05": "近 30 天已收到 2 次行銷",
  };
  funnel.layers.forEach((l, li) => {
    for (let j = 0; j < Math.min(4, l.removed); j++) {
      const i = 200 + li * 10 + j;
      excluded.push({
        customer_id: `M${String(500 + i * 7).padStart(4, "0")}`,
        masked_name: person(i),
        advisor_name: ADVISORS[i % ADVISORS.length].advisor_name,
        rule_id: l.rule_id,
        reason: reasons[l.rule_id] ?? l.label,
        can_add_back: l.rule_id === "R-MK05",
      });
    }
  });
  return { excluded, kyc_renew: excluded.filter((e) => e.rule_id === "R-MK03") };
}

function buildEstimate(reach: number, budget: number): Estimate {
  const response_rate = 0.185;
  const conversion_rate = 0.042;
  const responses = Math.round(reach * response_rate);
  const conversions = Math.round(reach * conversion_rate);
  const new_aum = conversions * 2_950_000;
  const cost = Math.round(reach * 480 + 6000);
  const revenue = Math.round(new_aum * 0.012);
  const roi = Math.round(((revenue - cost) / Math.max(cost, 1)) * 1000) / 1000;
  return {
    reach, response_rate, responses, conversion_rate, conversions, new_aum, cost, revenue, roi,
    low_sample: false, sample_size: 1840,
    lines: [
      { key: "reach", label: "觸及", value: reach, unit: "人", how: "最終名單人數" },
      { key: "responses", label: "預估回應", value: responses, unit: "人", how: `${reach} × 18.5%（過去 3 檔同類活動，樣本 1,840 人）` },
      { key: "conversions", label: "預估轉換", value: conversions, unit: "人", how: `${reach} × 4.2%` },
      { key: "new_aum", label: "預估新增資產", value: new_aum, unit: "元", how: `${conversions} 人 × 平均 295 萬` },
      { key: "cost", label: "預估成本", value: cost, unit: "元", how: `${reach} 人 × 每人 480 元（理專時間＋通路）＋ EDM 製作 6,000 元；預算 ${budget.toLocaleString("zh-TW")} 元` },
      { key: "roi", label: "預估投報", value: roi, unit: "%", how: `（預估手續費收入 ${revenue.toLocaleString("zh-TW")} 元（新增資產 × 1.2%）− 成本）÷ 成本` },
    ],
  };
}

// ---- 文案預檢（模擬 C 的 run_ad_rules ＋ R-MK10、R-MK11）----
export function checkCopy(channel: Channel, text: string): { status: MkCopy["status"]; checks: CopyCheck[] } {
  const checks: CopyCheck[] = [];
  const hit = text.match(/穩穩領息|保本|保證|穩賺|零風險|無風險/);
  if (hit)
    checks.push({ rule_id: "R-CP01", severity: "BLOCK", quote: hit[0], message: "暗示保本或固定收益", suggestion: "改成「定期配息機會（配息可能來自本金）」" });
  const mass = channel !== "advisor_script";
  if (mass && (!/拒收|退訂|拒絕行銷/.test(text) || !text.includes("示範銀行")))
    checks.push({ rule_id: "R-MK10", severity: "BLOCK", message: "缺拒絕行銷方式或本行名稱", suggestion: "結尾加「示範銀行 拒收請回覆 N」" });
  if (channel === "sms" && text.length > 70)
    checks.push({ rule_id: "SMS-70", severity: "BLOCK", message: `簡訊超過 70 字（${text.length} 字）` });
  if (mass && /基金/.test(text) && /\d+(\.\d+)?\s*%/.test(text))
    checks.push({ rule_id: "R-MK11", severity: "BLOCK", message: "大眾通路不能點名基金並附報酬數字", suggestion: "改成邀約面談" });
  if (!checks.length && channel === "advisor_script" && !text.includes("配息可能來自本金"))
    checks.push({ rule_id: "R-CP07", severity: "WARN", message: "建議提醒「配息可能來自本金」" });
  const status = checks.some((c) => c.severity === "BLOCK") ? "block" : checks.length ? "warn" : "pass";
  return { status, checks };
}

function makeCopy(channel: Channel, text: string, by: "agent" | "user" | "compliance", prev?: MkCopy): MkCopy {
  const { status, checks } = checkCopy(channel, text);
  const version = (prev?.version ?? 0) + 1;
  return {
    channel, text, version, status, checks, char_count: text.length,
    history: [...(prev?.history ?? []), { version, text, by, status, checks, at: now() }],
    revised_by_compliance: by === "compliance" || !!prev?.revised_by_compliance,
  };
}

const FINAL_COPIES: Record<Channel, string> = {
  advisor_script:
    "○先生／小姐您好，我是示範銀行的理專。您 1 月有一筆定存到期，想約您 20 分鐘聊聊到期後的安排，例如投資等級債券基金的定期配息機會；配息可能來自本金，基金有賺有賠，我會把風險說清楚，您再決定。",
  line: "【示範銀行】您的定存即將到期？歡迎預約理專，聊聊到期後的配置與定期配息機會。投資有風險，詳情請洽理專。拒收請點選單「停止接收行銷訊息」。",
  sms: "示範銀行：您的定存即將到期，歡迎預約理專聊聊到期後的安排。投資有風險。拒收請回覆N",
  edm: "示範銀行｜年底定存到期，資金怎麼安排？\n邀請您預約 20 分鐘理財健診，了解投資等級債券基金等選擇與風險。基金投資有賺有賠，申購前請詳閱公開說明書。\n如不願再收到本行行銷信件，請點此退訂（拒絕行銷）。",
};
const FIRST_DRAFT: Partial<Record<Channel, string>> = {
  line: "【示範銀行】定存到期別讓錢睡著！投資等級債券基金穩穩領息，歡迎預約理專。拒收請點選單「停止接收行銷訊息」。",
  sms: "示範銀行：您的定存即將到期，歡迎預約理專聊聊到期後的安排。投資有風險。",
};

const PLAN_TEXT: Record<string, [string, string, PlanSection["by"]]> = {
  background: ["一、背景與目標", "1～2 月有定存到期、現金比例超過 40% 的客戶 486 位。目標：邀約面談，協助客戶依風險屬性安排到期資金。", "agent"],
  segment: ["二、目標客群", "35～64 歲、1～2 月定存到期、現金比例 > 40%，共 486 位；以穩健型為主。", "both"],
  screening: ["三、名單與合規篩選", "程式依 R-MK01～R-MK05 逐層剔除，最終名單 312 位（見下表）。", "program"],
  product: ["四、商品與適合度", "示範全球投資等級債券基金（RR2）。保守型以上可承受；65 歲以上只走理專面談（R-MK04）。", "both"],
  channels: ["五、通路與文案", "理專話術、LINE、簡訊、EDM 四篇；全部通過預檢後送法遵檢核。", "program"],
  estimate: ["六、預估成效與預算", "以過去同類活動回應率 18.5%、轉換率 4.2% 預估（見下表）。以上皆為預估。", "program"],
  schedule: ["七、執行時程與分工", "核准後派發；理專 14 天內聯繫完畢，第 15 天追蹤成效。", "both"],
  risks: ["八、風險與注意事項", "配息不代表報酬，配息可能來自本金；高齡客戶僅限面談並加強說明；系統不發送任何訊息。", "agent"],
};
const PLAN_IDS = Object.keys(PLAN_TEXT);
const planSection = (id: string): PlanSection => ({ section_id: id, title: PLAN_TEXT[id][0], text: PLAN_TEXT[id][1], by: PLAN_TEXT[id][2] });

const PROGRESS_LABELS = ["讀目標與商品", "建客群", "篩名單", "預估成效", "寫企劃書", "寫文案", "完成"];
const freshProgress = (): ProgressItem[] => PROGRESS_LABELS.map((label, i) => ({ no: i + 1, label, state: "todo" }));

// ---- 狀態 ----
interface State {
  campaigns: Campaign[];
  tasks: LeadTask[];
  seq: number;
  actions: Record<string, { campaign_id: string; tool: string }>;
}

function goalOf(productId: string, objective: Objective, budget: number, start = "2026-12-15", end = "2027-02-28"): CampaignGoal {
  const p = PRODUCTS.find((x) => x.product_id === productId);
  return {
    product_id: productId, product_name: p?.name ?? "（未選商品）", product_rr: p?.rr ?? 0,
    objective, objective_label: OBJECTIVE_LABEL[objective], budget, start, end,
  };
}

function blank(id: string, name: string, goal: CampaignGoal, opportunity_id: string | null): Campaign {
  return {
    campaign_id: id, name, status: "planning", status_label: "企劃中", owner_name: "蔡企劃", created_at: now(), updated_at: now(),
    opportunity_id, goal, segment: null, funnel: null, audience: [], excluded: [], kyc_renew: [], estimate: null, copies: [], plan: [],
    compliance: { case_id: null, status: "none", status_label: "未送" },
    approval: { status: "none", status_label: "未送" },
    dispatch: null, pending_actions: [], progress: freshProgress(), session_id: `mock-${id}`,
  };
}

/** 已完成的示範活動（MK-002、MK-003） */
function finished(c: Campaign, conditions: SegmentCondition[], closed: boolean): Campaign {
  const segment = buildSegment(conditions);
  const funnel = buildFunnel(segment.count);
  const { excluded, kyc_renew } = buildExcluded(funnel);
  const leads = funnel.by_advisor.map((a) => Math.min(MAX_LEADS, a.count));
  return {
    ...c, segment, funnel, excluded, kyc_renew, audience: buildAudience(funnel),
    estimate: buildEstimate(funnel.final, c.goal.budget),
    copies: CHANNELS.map((ch) => makeCopy(ch, FINAL_COPIES[ch], "agent")),
    plan: PLAN_IDS.map(planSection),
    status: closed ? "closed" : "dispatched", status_label: closed ? "已結案" : "已派發",
    compliance: { case_id: closed ? "CP-001" : "CP-002", status: "approve", status_label: "同意", decided_at: "2026-11-20 15:00" },
    approval: { status: "approved", status_label: "已核准", by: "鄭主管", at: "2026-11-21 10:00" },
    dispatch: {
      dispatched_at: "2026-11-21 10:05", by: "鄭主管", total: leads.reduce((a, b) => a + b, 0), queued: funnel.queued,
      per_advisor: funnel.by_advisor.map((a, i) => ({
        advisor_id: a.advisor_id, advisor_name: a.advisor_name, leads: leads[i],
        contacted: closed ? leads[i] : Math.round(leads[i] * 0.6), interested: Math.round(leads[i] * (closed ? 0.22 : 0.15)), declined: Math.round(leads[i] * 0.08),
      })),
    },
    progress: freshProgress().map((p) => ({ ...p, state: "done" })),
  };
}

function initial(): State {
  const mk1 = blank("MK-001", "年底定存到期・穩健配置", goalOf("WP-004", "reallocate", 180000), "OP-01");
  const mk2 = finished(blank("MK-002", "KYC 到期提醒", goalOf("", "kyc_update", 60000, "2026-11-21", "2026-12-20"), "OP-02"),
    [{ field: "kyc_days_left", op: "<=", value: 30, label: "KYC 30 天內到期" }, { field: "age", op: "between", value: [30, 70], label: "年齡 30～70" }], false);
  const mk3 = finished(blank("MK-003", "秋季配置健診", goalOf("WP-011", "checkup", 120000, "2026-09-01", "2026-10-31"), "OP-03"),
    [{ field: "max_asset_class_ratio", op: ">", value: 0.6, label: "單一資產 > 60%" }, { field: "age", op: "between", value: [40, 64], label: "年齡 40～64" }], true);
  const tasks: LeadTask[] = [
    { task_id: "LT-MK002-W007", campaign_id: "MK-002", campaign_name: mk2.name, tag: "KYC 更新", customer_id: "W007", customer_name: "張詩涵（虛構）", advisor_id: "A001", status: "contacted", opt_out: false, due: "2026-12-20", updated_at: "2026-11-25 14:00" },
  ];
  return { campaigns: [mk1, mk2, mk3], tasks, seq: 4, actions: {} };
}

let state: State = (() => {
  try {
    const raw = sessionStorage.getItem(STORE_KEY);
    if (raw) return JSON.parse(raw) as State;
  } catch {
    /* 壞掉就重來 */
  }
  return initial();
})();

const save = () => sessionStorage.setItem(STORE_KEY, JSON.stringify(state));
const clone = <T,>(x: T): T => JSON.parse(JSON.stringify(x)) as T;

function get(id: string): Campaign {
  const c = state.campaigns.find((x) => x.campaign_id === id);
  if (!c) throw new Error(`找不到活動 ${id}`);
  return c;
}
function put(c: Campaign): Campaign {
  c.updated_at = now();
  state.campaigns = state.campaigns.map((x) => (x.campaign_id === c.campaign_id ? c : x));
  save();
  return clone(c);
}

function recompute(c: Campaign, conditions: SegmentCondition[]) {
  c.segment = buildSegment(conditions);
  c.funnel = buildFunnel(c.segment.count);
  c.audience = buildAudience(c.funnel);
  Object.assign(c, buildExcluded(c.funnel));
  c.estimate = buildEstimate(c.funnel.final, c.goal.budget);
}

let callSeq = 1;
function* toolPair(tool: string, input: Record<string, unknown>, summary: string, result: unknown = {}): Generator<MkEvent> {
  const call_id = `mc${callSeq++}`;
  yield { type: "tool_call", call_id, tool, input, requires_confirmation: false };
  yield { type: "tool_result", call_id, tool, ok: true, summary, result };
}

async function play(events: Iterable<MkEvent>, onEvent: (e: MkEvent) => void, gap = 260) {
  for (const e of events) {
    onEvent(e);
    await sleep(e.type === "campaign_progress" || e.type === "funnel_updated" ? gap * 2 : gap);
  }
}

function progress(c: Campaign, no: number, st: ProgressItem["state"]): MkEvent {
  c.progress = (c.progress.length ? c.progress : freshProgress()).map((p) => (p.no === no ? { ...p, state: st } : p));
  return { type: "campaign_progress", campaign_id: c.campaign_id, no, label: PROGRESS_LABELS[no - 1], state: st };
}

function* runScript(c: Campaign): Generator<MkEvent> {
  const id = c.campaign_id;
  c.progress = freshProgress();
  yield { type: "turn_start", provider: "mock", model: "mock-marketing" };
  yield progress(c, 1, "running");
  yield* toolPair("get_campaign", { campaign_id: id }, `${id} ${c.name}`);
  yield* toolPair("search_bank_docs", { query: `${c.goal.product_name} 行銷 宣傳資料` }, "找到 WP-004 說明書、KB-POL-06 宣傳資料要點");
  yield progress(c, 1, "done");

  yield progress(c, 2, "running");
  const conditions = c.segment?.conditions.length ? c.segment.conditions : OPPORTUNITIES.find((o) => o.opportunity_id === c.opportunity_id)?.conditions ?? BASE_CONDITIONS;
  recompute(c, conditions);
  yield* toolPair("build_segment", { conditions }, `符合條件 ${c.segment!.count} 人`);
  yield { type: "segment_updated", campaign_id: id, segment: c.segment! };
  yield progress(c, 2, "done");

  yield progress(c, 3, "running");
  yield* toolPair("screen_audience", { campaign_id: id }, `最終名單 ${c.funnel!.final} 人`);
  yield { type: "funnel_updated", campaign_id: id, funnel: c.funnel!, audience: c.audience, excluded: c.excluded, kyc_renew: c.kyc_renew };
  yield progress(c, 3, "done");

  yield progress(c, 4, "running");
  yield* toolPair("estimate_campaign", { campaign_id: id }, `預估回應 ${c.estimate!.responses} 人、轉換 ${c.estimate!.conversions} 人`);
  yield { type: "estimate_updated", campaign_id: id, estimate: c.estimate! };
  yield progress(c, 4, "done");

  yield progress(c, 5, "running");
  c.plan = [];
  for (const sid of PLAN_IDS) {
    c.plan.push(planSection(sid));
    yield* toolPair("write_plan_section", { section_id: sid }, `${PLAN_TEXT[sid][0]}：數字核對通過`);
  }
  yield progress(c, 5, "done");

  yield progress(c, 6, "running");
  c.copies = [];
  for (const ch of CHANNELS) {
    const first = FIRST_DRAFT[ch];
    if (first) {
      const bad = makeCopy(ch, first, "agent");
      c.copies = [...c.copies.filter((x) => x.channel !== ch), bad];
      yield* toolPair("draft_copy", { channel: ch, text: first }, `預檢沒過：${bad.checks.map((k) => k.rule_id).join("、")}`);
      yield { type: "copy_checked", campaign_id: id, copy: bad, passed: false };
      yield { type: "thought", text: ch === "line" ? "「穩穩領息」會讓人以為保本保息，改寫。" : "簡訊漏了拒收說明，補上。" };
      const good = makeCopy(ch, FINAL_COPIES[ch], "agent", bad);
      c.copies = [...c.copies.filter((x) => x.channel !== ch), good];
      yield* toolPair("draft_copy", { channel: ch, text: FINAL_COPIES[ch] }, "預檢通過");
      yield { type: "copy_checked", campaign_id: id, copy: good, passed: true };
    } else {
      const good = makeCopy(ch, FINAL_COPIES[ch], "agent");
      c.copies = [...c.copies, good];
      yield* toolPair("draft_copy", { channel: ch, text: FINAL_COPIES[ch] }, good.status === "block" ? "預檢沒過" : "預檢通過");
      yield { type: "copy_checked", campaign_id: id, copy: good, passed: good.status !== "block" };
    }
  }
  yield progress(c, 6, "done");
  yield progress(c, 7, "done");
  yield { type: "message", text: `企劃草稿完成：最終名單 ${c.funnel!.final} 人，四篇文案都通過預檢。請檢查文案後按「送法遵檢核」。`, citations: [] };
  yield { type: "campaign_updated", campaign: clone(c) };
  yield { type: "done", status: "completed" };
}

function card(c: Campaign, tool: string) {
  const e = c.estimate;
  const dispatchFields = tool === "dispatch_leads";
  const sendNow = c.funnel ? c.funnel.final - c.funnel.queued : 0;
  return {
    title: dispatchFields ? "派發名單給理專" : "送主管核准企劃",
    fields: [
      { label: "活動", value: `${c.campaign_id} ${c.name}` },
      { label: dispatchFields ? "本波派發" : "名單人數", value: dispatchFields ? `${sendNow} 人（另 ${c.funnel?.queued ?? 0} 人排下一波）` : `${c.funnel?.final ?? 0} 人` },
      { label: "預算", value: `${c.goal.budget.toLocaleString("zh-TW")} 元` },
      { label: "預估投報", value: e ? `${Math.round(e.roi * 100)}%` : "—" },
      { label: "法遵", value: `${c.compliance.status_label}${c.compliance.case_id ? ` ${c.compliance.case_id}` : ""}` },
      ...(dispatchFields ? [{ label: "主管", value: c.approval.status_label }] : []),
    ],
    notice: dispatchFields ? "系統不會發送任何簡訊、LINE、Email，只把名單派給理專。" : "只有行銷主管能確認。",
  };
}

async function askConfirm(id: string, tool: string, onEvent: (e: MkEvent) => void) {
  const c = get(id);
  const action_id = `ACT-${state.seq++}`;
  const cd = card(c, tool);
  state.actions[action_id] = { campaign_id: id, tool };
  c.pending_actions = [...c.pending_actions.filter((p) => p.tool !== tool), { action_id, tool, card: cd }];
  if (tool === "submit_plan_for_approval") {
    c.status = "approval";
    c.status_label = "待主管";
    c.approval = { status: "pending", status_label: "待確認" };
  }
  put(c);
  const call_id = `mc${callSeq++}`;
  await play(
    [
      { type: "tool_call", call_id, tool, input: { campaign_id: id }, requires_confirmation: true },
      { type: "confirmation_required", action_id, call_id, tool, input: { campaign_id: id }, card: cd },
      { type: "campaign_updated", campaign: clone(c) },
      { type: "done", status: "awaiting_confirmation" },
    ],
    onEvent,
  );
}

function dispatchNow(c: Campaign) {
  const f = c.funnel!;
  const per = f.by_advisor.map((a) => ({ advisor_id: a.advisor_id, advisor_name: a.advisor_name, leads: Math.min(MAX_LEADS, a.count), contacted: 0, interested: 0, declined: 0 }));
  c.dispatch = { dispatched_at: now(), by: "鄭主管", total: per.reduce((s, p) => s + p.leads, 0), queued: f.queued, per_advisor: per };
  c.status = "dispatched";
  c.status_label = "已派發";
  const a001 = per.find((p) => p.advisor_id === "A001")?.leads ?? 0;
  const ids = ["W003", "W004", "W009"];
  const names: Record<string, string> = { W003: "林美華（虛構）", W004: "廖欣怡（虛構）", W009: "李俊傑（虛構）" };
  const tasks: LeadTask[] = [];
  for (let i = 0; i < a001; i++) {
    const cid = ids[i] ?? `M${String(100 + i * 13).padStart(4, "0")}`;
    tasks.push({
      task_id: `LT-${c.campaign_id}-${cid}`, campaign_id: c.campaign_id, campaign_name: c.name, tag: "年底定存", customer_id: cid,
      customer_name: names[cid] ?? person(i + 3), advisor_id: "A001", status: "todo", opt_out: false, due: "2026-12-31", updated_at: now(),
    });
  }
  state.tasks = [...state.tasks.filter((t) => t.campaign_id !== c.campaign_id), ...tasks];
}

const summary = (c: Campaign): CampaignSummary => ({
  campaign_id: c.campaign_id, name: c.name, status: c.status, status_label: c.status_label,
  audience_count: c.funnel?.final ?? null, compliance_status: c.compliance.status, updated_at: c.updated_at,
});

/** 法遵（流程 C）模擬：送出 3 秒後回「修改後同意」，LINE 一處修訂 */
function scheduleComplianceDecision(id: string) {
  window.setTimeout(() => {
    const c = get(id);
    if (c.compliance.status !== "reviewing") return;
    const line = c.copies.find((x) => x.channel === "line");
    const revisions = [];
    if (line) {
      const after = line.text.replace("投資有風險", "基金投資有賺有賠，配息可能來自本金");
      if (after !== line.text) {
        revisions.push({ channel: "line" as Channel, before: line.text, after });
        c.copies = c.copies.map((x) => (x.channel === "line" ? makeCopy("line", after, "compliance", x) : x));
      }
    }
    c.compliance = { ...c.compliance, status: "conditional", status_label: "修改後同意", decided_at: now(), revisions };
    if (c.status === "compliance") {
      c.status = "planning";
      c.status_label = "企劃中";
    }
    put(c);
  }, 3000);
}

export const mock = {
  campaigns: async (): Promise<CampaignSummary[]> => state.campaigns.map(summary),
  campaign: async (id: string): Promise<Campaign> => clone(get(id)),
  create: async (body: NewCampaignBody): Promise<Campaign> => {
    const op = OPPORTUNITIES.find((o) => o.opportunity_id === body.opportunity_id);
    const id = `MK-${String(state.seq++).padStart(3, "0")}`;
    const c = blank(
      id,
      body.name ?? op?.title ?? "新活動",
      goalOf(body.product_id ?? op?.product_ids[0] ?? "", body.objective ?? op?.objective ?? "reallocate", body.budget ?? 100000, body.start, body.end),
      op?.opportunity_id ?? null,
    );
    state.campaigns = [c, ...state.campaigns];
    save();
    return clone(c);
  },
  patchGoal: async (id: string, goal: Partial<CampaignGoal>): Promise<Campaign> => {
    const c = get(id);
    const g = { ...c.goal, ...goal };
    c.goal = goalOf(g.product_id, g.objective, Number(g.budget) || 0, g.start, g.end);
    if (c.funnel) c.estimate = buildEstimate(c.funnel.final, c.goal.budget);
    return put(c);
  },
  run: async (id: string, onEvent: (e: MkEvent) => void): Promise<void> => {
    const c = get(id);
    const events = [...runScript(c)];
    put(c);
    await play(events, onEvent);
  },
  patchSegment: async (id: string, conditions: SegmentCondition[]): Promise<Campaign> => {
    await sleep(250);
    const c = get(id);
    recompute(c, conditions);
    return put(c);
  },
  patchCopy: async (id: string, channel: Channel, text: string): Promise<Campaign> => {
    await sleep(200);
    const c = get(id);
    const prev = c.copies.find((x) => x.channel === channel);
    const next = makeCopy(channel, text, "user", prev);
    c.copies = prev ? c.copies.map((x) => (x.channel === channel ? next : x)) : [...c.copies, next];
    return put(c);
  },
  addBack: async (id: string, customerId: string, reason: string): Promise<Campaign> => {
    const c = get(id);
    const row = c.excluded.find((x) => x.customer_id === customerId);
    if (!row) throw new Error("找不到這位客戶");
    if (!row.can_add_back) throw new Error(`${row.rule_id} 剔除的客戶不能手動加回`);
    if (!reason.trim()) throw new Error("加回要寫理由");
    c.excluded = c.excluded.filter((x) => x.customer_id !== customerId);
    c.audience = [
      { customer_id: row.customer_id, masked_name: row.masked_name, segment: "SG05", segment_name: "家庭理財・穩健", advisor_id: "A002", advisor_name: row.advisor_name, channels: ["advisor_script"], flags: [], added_back: { reason } },
      ...c.audience,
    ];
    if (c.funnel) {
      c.funnel = { ...c.funnel, final: c.funnel.final + 1 };
      c.estimate = buildEstimate(c.funnel.final, c.goal.budget);
    }
    return put(c);
  },
  submitCompliance: async (id: string, onEvent: (e: MkEvent) => void): Promise<void> => {
    await sleep(400);
    const c = get(id);
    if (c.copies.some((x) => x.status === "block")) throw new Error("還有文案沒通過預檢");
    c.compliance = { case_id: "CP-004", status: "reviewing", status_label: "審查中", submitted_at: now() };
    c.status = "compliance";
    c.status_label = "待法遵";
    scheduleComplianceDecision(id);
    const saved = put(c);
    await play(
      [
        ...toolPair("submit_copy_to_compliance", { campaign_id: id }, "已建立法遵案件 CP-004（審查中）"),
        { type: "campaign_updated", campaign: saved },
        { type: "done", status: "completed" },
      ],
      onEvent,
      200,
    );
  },
  requestApproval: (id: string, onEvent: (e: MkEvent) => void) => askConfirm(id, "submit_plan_for_approval", onEvent),
  dispatch: (id: string, onEvent: (e: MkEvent) => void) => askConfirm(id, "dispatch_leads", onEvent),
  decide: async (_campaignId: string, actionId: string, approve: boolean, onEvent: (e: MkEvent) => void): Promise<void> => {
    const a = state.actions[actionId];
    if (!a) throw new Error("確認卡已失效");
    delete state.actions[actionId];
    const c = get(a.campaign_id);
    c.pending_actions = c.pending_actions.filter((p) => p.action_id !== actionId);
    let text = "已取消。";
    if (a.tool === "submit_plan_for_approval") {
      c.approval = approve ? { status: "approved", status_label: "已核准", by: "鄭主管", at: now() } : { status: "none", status_label: "未送" };
      c.status = approve ? "approval" : "planning";
      c.status_label = approve ? "待派發" : "企劃中";
      if (approve) text = "主管已核准企劃。下一步：派發名單。";
    } else if (approve) {
      dispatchNow(c);
      text = `已派發 ${c.dispatch!.total} 位客戶給 6 位理專（另 ${c.dispatch!.queued} 位排下一波）。沒有發送任何訊息。`;
    }
    put(c);
    window.dispatchEvent(new Event("marketing:tasks-changed"));
    await play(
      [
        { type: "tool_result", call_id: "", tool: a.tool, ok: true, summary: text, result: {}, decision: approve ? "approved" : "rejected" },
        { type: "message", text, citations: [] },
        { type: "campaign_updated", campaign: clone(c) },
        { type: "done", status: "completed" },
      ],
      onEvent,
      150,
    );
  },
  opportunities: async (): Promise<Opportunity[]> => clone(OPPORTUNITIES),
  products: async (): Promise<ProductOption[]> => clone(PRODUCTS),
  tasks: async (): Promise<LeadTask[]> => clone(state.tasks.filter((t) => t.advisor_id === "A001")),
  patchTask: async (taskId: string, body: { status: LeadStatus; opt_out?: boolean }): Promise<LeadTask> => {
    const t = state.tasks.find((x) => x.task_id === taskId);
    if (!t) throw new Error("找不到任務");
    t.status = body.status;
    t.opt_out = !!body.opt_out;
    t.updated_at = now();
    const c = state.campaigns.find((x) => x.campaign_id === t.campaign_id);
    const p = c?.dispatch?.per_advisor.find((x) => x.advisor_id === t.advisor_id);
    if (c && p) {
      const mine = state.tasks.filter((x) => x.campaign_id === c.campaign_id && x.advisor_id === t.advisor_id);
      p.contacted = mine.filter((x) => x.status !== "todo").length;
      p.interested = mine.filter((x) => x.status === "interested").length;
      p.declined = mine.filter((x) => x.status === "declined").length;
    }
    save();
    return clone(t);
  },
  chat: async (_sessionId: string, message: string, onEvent: (e: MkEvent) => void): Promise<void> => {
    const text = /穩穩領息|保證|保本/.test(message)
      ? "「穩穩領息」會讓客戶以為配息固定、本金不會少，屬於暗示保本保息（R-CP01）。可以改成「定期配息機會（配息可能來自本金）」。"
      : /剔除|拒絕|加回/.test(message)
        ? "拒絕行銷（R-MK01）、風險屬性不適合（R-MK02）、KYC 過期（R-MK03）由程式剔除，不能手動加回；近 30 天已行銷 2 次（R-MK05）可以寫理由加回。"
        : "（示範模式）我可以解釋漏斗為什麼剔除某些人、某句文案為什麼沒過預檢，或幫你把文案改溫和一點。";
    await play(
      [
        { type: "turn_start", provider: "mock", model: "mock-marketing" },
        { type: "message", text, citations: [] },
        { type: "done", status: "completed" },
      ],
      onEvent,
      300,
    );
  },
  /** 示範模式重來（頁面上的「重置示範」） */
  reset: () => {
    state = initial();
    save();
  },
};
