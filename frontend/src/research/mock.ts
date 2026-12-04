// 投研報告的假資料與劇本（只在網址帶 ?demo=1 時用；後端 E1／E2 好了就走真的 API）。
// 劇本照 README 17.7（變更文件第 11 節）：起草 → 2 個 BLOCK（R-RS04 價位預測、R-RS06 證據不足）→ Agent 自己修 → 通過
// → AI 審稿 4 題（1 題 high）→ 研究員回覆 → 產生客戶版、送法遵（修改後同意）→ 送主管發布確認卡 → 發布 → 知識庫多 RS-2026-11。
// 數字取自 data/wealth/market_monthly.json 2026-11（模擬資料），不是真實市場。
import type { ResearchApi } from "./researchApi";
import type {
  ChartSpec,
  HouseViewRow,
  Move,
  ReportSummary,
  ResearchEvent,
  ResearchReport,
  RsCheck,
  RsFact,
  RsMacro,
  RsNews,
  RsReviewQuestion,
  RsRuleResult,
  RsSection,
  SnapshotRow,
  Stance,
} from "./types";

const AS_OF = "2026-11-30";
const SRC = "示範市場資料（模擬，market_monthly.json）";
const sleep = (ms: number) => new Promise((r) => window.setTimeout(r, ms));
const now = () => new Date().toISOString().slice(0, 19);
const clone = <T,>(x: T): T => JSON.parse(JSON.stringify(x)) as T;
const pct = (x: number, d = 1) => `${x > 0 ? "+" : x < 0 ? "−" : ""}${Math.abs(x * 100).toFixed(d)}%`;

// ---------- 市場快照（get_market_snapshot） ----------
// [id, 名稱, 1M, 3M, YTD, 1Y, 波動, 最大回撤]
const RAW: [string, string, number, number, number, number, number, number][] = [
  ["TECH", "示範科技股", 0.1319, 0.2214, 0.3259, 0.2809, 0.2261, -0.108],
  ["US_EQ", "示範美國股票", 0.0904, 0.1311, 0.2215, 0.2306, 0.1442, -0.0927],
  ["GL_EQ", "示範全球股票", 0.0808, 0.0762, 0.1828, 0.2152, 0.1343, -0.0726],
  ["MULTI", "示範多重資產", 0.056, 0.0526, 0.1312, 0.137, 0.073, -0.0237],
  ["TW_EQ", "示範台灣股票", 0.0445, 0.056, 0.2016, 0.0924, 0.1826, -0.0909],
  ["GL_HY", "示範非投資等級債", 0.0434, 0.0335, 0.1284, 0.1255, 0.0712, -0.0223],
  ["EM_SINGLE", "示範新興股票", 0.0377, 0.0112, 0.2892, 0.1414, 0.2632, -0.1818],
  ["GL_IG", "示範投資等級債", 0.0333, 0.0527, 0.0972, 0.091, 0.0549, -0.0317],
  ["GL_GOV", "示範全球公債", 0.0304, 0.0392, 0.0643, 0.0465, 0.0512, -0.0283],
  ["USD_MM", "示範美元貨幣市場", 0.0035, 0.01, 0.0373, 0.041, 0.0009, 0],
  ["TWD_MM", "示範台幣貨幣市場", 0.001, 0.003, 0.0107, 0.0117, 0.0002, 0],
  ["USDTWD", "美元兌台幣（模擬）", -0.0037, -0.0268, -0.0114, 0.0029, 0.0447, -0.0313],
  ["EM_BOND", "示範新興市場債", -0.0125, 0.0007, 0.0873, 0.0843, 0.0997, -0.0618],
  ["GOLD", "示範黃金", -0.0148, -0.0166, 0.0898, 0.0659, 0.1235, -0.0678],
];
const SNAPSHOT: SnapshotRow[] = RAW.map(([index_id, name, ret_1m, ret_3m, ret_ytd, ret_1y, vol_1y, max_drawdown], i) => ({
  index_id, name, ret_1m, ret_3m, ret_ytd, ret_1y, vol_1y, max_drawdown, rank_1m: i + 1,
}));
const NAME = Object.fromEntries(SNAPSHOT.map((s) => [s.index_id, s.name]));

function buildFacts(): Record<string, RsFact> {
  const f: Record<string, RsFact> = {};
  for (const s of SNAPSHOT) {
    const add = (k: string, label: string, v: number, method: string) =>
      (f[`D-${s.index_id}-${k}`] = { fact_id: `D-${s.index_id}-${k}`, label: `${s.name} ${label}`, value: v, display: pct(v), method, source: SRC, as_of: AS_OF });
    add("1M", "11 月報酬", s.ret_1m, "2026-11 月報酬");
    add("3M", "近 3 個月報酬", s.ret_3m, "2026-09～11 月報酬連乘");
    add("YTD", "年初至今報酬", s.ret_ytd, "2026-01～11 月報酬連乘");
    add("1Y", "近 1 年報酬", s.ret_1y, "2025-12～2026-11 月報酬連乘");
  }
  const z = (id: string, v: number) =>
    (f[`D-${id}-Z`] = { fact_id: `D-${id}-Z`, label: `${NAME[id]} 11 月報酬的標準差倍數`, value: v, display: `${v > 0 ? "+" : ""}${v.toFixed(1)}σ`, method: "（本月報酬 − 過去 60 個月平均）÷ 標準差；門檻 2σ（工程預設）", source: SRC, as_of: AS_OF });
  z("MULTI", 2.24);
  z("GL_GOV", 2.01);
  z("TECH", 1.97);
  for (const m of MACRO)
    f[m.indicator_id] = { fact_id: m.indicator_id, label: m.name, value: m.latest, display: `${m.latest}${m.unit}（前值 ${m.previous}${m.unit}）`, method: `公布日 ${m.released_on}`, source: "示範總經資料（虛構）", as_of: m.released_on };
  f["D-STRESS-2022"] = { fact_id: "D-STRESS-2022", label: "標準組合在「2022 股債同跌」情境的損益", value: -0.142, display: "−14.2%", method: "沿用 run_stress_test，標準組合（股 50／債 40／現金 10）", source: "示範壓力情境（scenarios.json）", as_of: AS_OF };
  f["D-STRESS-RATE"] = { fact_id: "D-STRESS-RATE", label: "標準組合在「利率急升 100bp」情境的損益", value: -0.061, display: "−6.1%", method: "沿用 run_stress_test，標準組合", source: "示範壓力情境（scenarios.json）", as_of: AS_OF };
  return f;
}

// ---------- 新聞與總經（get_news、get_macro；虛構） ----------
const NEWS: RsNews[] = [
  { news_id: "N-11-02", date: "2026-11-06", title: "示範央行會後聲明偏鴿，市場上修 12 月降息機率", body: "示範央行維持利率不變，但聲明刪除「進一步緊縮」字眼，期貨市場隱含的 12 月降息機率升至七成。", topics: ["利率"], assets: ["ig_bond", "gov_bond"], source_label: "示範財經社", cited: false },
  { news_id: "N-11-05", date: "2026-11-12", title: "示範美國 CPI 年增率小幅回升至 3.1%", body: "能源與房租帶動 10 月 CPI 年增率高於前值，核心物價持平；分析師認為降息步調可能放緩。", topics: ["通膨"], assets: ["ig_bond", "us_equity"], source_label: "示範經濟日報", cited: false },
  { news_id: "N-11-08", date: "2026-11-15", title: "AI 伺服器訂單續強，示範科技股財報優於預期", body: "多家示範科技公司上修全年營收展望，帶動科技類股單月大漲。", topics: ["科技"], assets: ["us_equity", "tw_equity"], source_label: "示範財經社", cited: false },
  { news_id: "N-11-09", date: "2026-11-18", title: "新興市場資金連三週淨流出", body: "示範資金流向統計顯示，新興市場股債基金連續三週淨流出，以亞洲以外地區為主。", topics: ["資金流向"], assets: ["em_equity", "em_bond"], source_label: "示範投資週刊", cited: false },
  { news_id: "N-11-12", date: "2026-11-20", title: "地緣政治升溫，部分新興國家貨幣走弱", body: "區域衝突消息使部分新興國家貨幣單週貶值，新興債利差擴大。", topics: ["地緣政治", "匯率"], assets: ["em_equity", "em_bond"], source_label: "示範國際新聞", cited: false },
  { news_id: "N-11-15", date: "2026-11-22", title: "台灣 10 月出口年增 18%，連 8 個月正成長", body: "電子零組件與資通產品出口創同期新高，示範主計機關上修全年成長率。", topics: ["出口"], assets: ["tw_equity"], source_label: "示範經濟日報", cited: false },
  { news_id: "N-11-21", date: "2026-11-26", title: "公債殖利率月線大跌，投資等級債吸引資金", body: "10 年期示範公債殖利率本月下滑約 35bp，投資等級債基金單週淨流入創今年新高。", topics: ["利率"], assets: ["ig_bond", "gov_bond"], source_label: "示範投資週刊", cited: false },
  { news_id: "N-11-27", date: "2026-11-28", title: "美元指數月線走弱，新台幣小幅升值", body: "降息預期升溫使美元走弱，新台幣兌美元本月小幅升值。", topics: ["匯率"], assets: ["usd"], source_label: "示範財經社", cited: false },
];
const MACRO: RsMacro[] = [
  { indicator_id: "MC-01", name: "示範美國 CPI 年增率", latest: 3.1, previous: 2.9, unit: "%", released_on: "2026-11-12", cited: false },
  { indicator_id: "MC-02", name: "示範政策利率", latest: 4.25, previous: 4.5, unit: "%", released_on: "2026-11-06", cited: false },
  { indicator_id: "MC-03", name: "示範台灣出口年增率", latest: 18.2, previous: 12.5, unit: "%", released_on: "2026-11-22", cited: false },
  { indicator_id: "MC-04", name: "示範美國 10 年期公債殖利率", latest: 3.85, previous: 4.2, unit: "%", released_on: "2026-11-28", cited: false },
  { indicator_id: "MC-05", name: "示範美國失業率", latest: 4.4, previous: 4.2, unit: "%", released_on: "2026-11-07", cited: false },
];

const MOVES: Move[] = [
  { move_id: "MV-01", kind: "sigma", index_id: "MULTI", name: NAME.MULTI, ret_1m: 0.056, z: 2.24, message: "11 月 +5.6%，超過過去 60 個月的 2 個標準差", fact_ids: ["D-MULTI-1M", "D-MULTI-Z"] },
  { move_id: "MV-02", kind: "sigma", index_id: "GL_GOV", name: NAME.GL_GOV, ret_1m: 0.0304, z: 2.01, message: "11 月 +3.0%，公債單月漲幅罕見", fact_ids: ["D-GL_GOV-1M", "D-GL_GOV-Z"] },
];

const CHARTS: ChartSpec[] = [
  { chart_id: "CH-01", type: "bar", title: "主要指數報酬：11 月 vs 年初至今", unit: "%", x_labels: SNAPSHOT.map((s) => s.name.replace("示範", "")),
    series: [{ name: "11 月", values: SNAPSHOT.map((s) => +(s.ret_1m * 100).toFixed(1)) }, { name: "年初至今", values: SNAPSHOT.map((s) => +(s.ret_ytd * 100).toFixed(1)) }],
    source: SRC, as_of: AS_OF, fact_ids: SNAPSHOT.map((s) => `D-${s.index_id}-1M`) },
  { chart_id: "CH-02", type: "line", title: "近 12 個月累積報酬", unit: "%",
    x_labels: ["25-12", "26-01", "26-02", "26-03", "26-04", "26-05", "26-06", "26-07", "26-08", "26-09", "26-10", "26-11"],
    series: [
      { name: "美國股票", values: [0.7, 8.3, 2.8, -1.7, 1.7, 2.7, 9.1, 8.0, 8.8, 12.4, 12.9, 23.1] },
      { name: "投資等級債", values: [-0.6, 2.6, 4.3, 3.2, 1.9, 1.0, 1.6, 2.7, 3.6, 3.0, 5.6, 9.1] },
      { name: "台灣股票", values: [-9.1, 1.0, -5.9, -4.9, -4.8, -4.4, 2.3, 5.7, 3.5, 5.4, 4.6, 9.2] },
    ], source: SRC, as_of: AS_OF, fact_ids: ["D-US_EQ-1Y", "D-GL_IG-1Y", "D-TW_EQ-1Y"] },
  { chart_id: "CH-03", type: "bar", title: "11 月報酬的標準差倍數（門檻 ±2σ）", unit: "σ", x_labels: ["多重資產", "全球公債", "科技股"],
    series: [{ name: "標準差倍數", values: [2.24, 2.01, 1.97] }], source: SRC, as_of: AS_OF, fact_ids: ["D-MULTI-Z", "D-GL_GOV-Z", "D-TECH-Z"] },
];

const HV_BASE: [HouseViewRow["asset"], string, Stance, string][] = [
  ["tw_equity", "台股", "overweight", "出口連續成長，獲利上修"],
  ["us_equity", "美股", "neutral", "評價偏高，等待財報確認"],
  ["em_equity", "新興股", "neutral", "基本面分歧"],
  ["ig_bond", "投資等級債", "neutral", "利率高檔震盪"],
  ["hy_bond", "非投資等級債", "neutral", "利差已窄"],
  ["usd", "美元", "neutral", "利差支撐與降息預期拉鋸"],
];
function houseView(emEvidence: string[]): HouseViewRow[] {
  return HV_BASE.map(([asset, name, prev, prev_reason]) => {
    const row: HouseViewRow = { asset, name, prev, prev_reason, stance: prev, reason: "維持上月看法", evidence: [], changed: false, ok: true, problem: "", edited_by: "agent" };
    if (asset === "tw_equity") Object.assign(row, { reason: "出口動能延續", evidence: ["MC-03", "N-11-15"] });
    if (asset === "ig_bond") Object.assign(row, { stance: "overweight", reason: "降息預期升溫、殖利率下滑，鎖住票息的時機", evidence: ["MC-02", "N-11-02", "D-GL_IG-1M"], changed: true });
    if (asset === "em_equity") Object.assign(row, { stance: "underweight", reason: "資金連續流出、貨幣走弱", evidence: emEvidence, changed: true });
    if (row.changed && row.evidence.length < 2) Object.assign(row, { ok: false, problem: `證據 ${row.evidence.length} 個，觀點變更至少要 2 個（R-RS06）` });
    return row;
  });
}

// ---------- 段落（write_report_section） ----------
const FORECAST = "美股科技指數年底可望上看新高，";
const KEYS: Record<number, string> = { 1: "highlights", 2: "market_review", 3: "macro_events", 4: "moves", 5: "house_view", 6: "risk_scenarios", 7: "talking_points", 90: "appendix" };
function sections(fixed: boolean): RsSection[] {
  const S = (no: number, title: string, rest: Partial<RsSection>): RsSection => ({
    section_id: String(no).padStart(2, "0"), no, key: KEYS[no] ?? "", title, cite_id: `RS-2026-11-${String(no).padStart(2, "0")}`, advisor_only: false,
    facts: [], view: "", chart_ids: [], table: null, updated_by: "agent", problems: [], ...rest,
  });
  return [
    S(1, "一頁重點", {
      facts: [
        { text: "示範投資等級債指數 11 月上漲 3.3%，年初至今 9.7%。", sources: ["D-GL_IG-1M", "D-GL_IG-YTD"] },
        { text: "示範科技股單月上漲 13.2%，帶動美國股票上漲 9.0%。", sources: ["D-TECH-1M", "D-US_EQ-1M"] },
        { text: "示範政策利率降至 4.25%，但示範美國 CPI 年增率回升至 3.1%。", sources: ["MC-02", "MC-01"] },
      ],
      view: "我們認為降息循環已開始，債券的配置價值浮現；通膨回升是需要留意的變數。",
    }),
    S(2, "市場回顧", {
      chart_ids: ["CH-01", "CH-02"],
      table: { columns: ["指數", "11 月", "3 個月", "年初至今", "1 年"], rows: SNAPSHOT.map((s) => [s.name, pct(s.ret_1m), pct(s.ret_3m), pct(s.ret_ytd), pct(s.ret_1y)]), source: SRC },
      facts: [
        { text: "股市全面上漲，示範全球股票 11 月 +8.1%，示範台灣股票 +4.5%。", sources: ["D-GL_EQ-1M", "D-TW_EQ-1M"] },
        { text: "AI 伺服器訂單續強，科技股財報優於預期。", sources: ["N-11-08"] },
        { text: "示範新興市場債 −1.3%、示範黃金 −1.5%，是本月少數下跌的資產。", sources: ["D-EM_BOND-1M", "D-GOLD-1M"] },
      ],
      view: fixed
        ? "科技股漲幅集中，我們認為短線波動可能加大，不宜追高；分批布局較為穩健。"
        : `${FORECAST}我們認為短線波動可能加大，不宜追高。`,
      problems: fixed ? [] : [{ rule_id: "R-RS04", severity: "BLOCK", message: "價位預測：「上看新高」", quote: "上看新高" }],
    }),
    S(3, "總經與事件", {
      table: { columns: ["指標", "最新", "前值", "公布日"], rows: MACRO.map((m) => [m.name, `${m.latest}${m.unit}`, `${m.previous}${m.unit}`, m.released_on]), source: "示範總經資料（虛構）" },
      facts: [
        { text: "示範央行將政策利率由 4.50% 降至 4.25%，會後聲明偏鴿。", sources: ["MC-02", "N-11-02"] },
        { text: "示範美國 CPI 年增率 3.1%，高於前值 2.9%。", sources: ["MC-01", "N-11-05"] },
        { text: "示範台灣出口年增 18.2%，連 8 個月正成長。", sources: ["MC-03", "N-11-15"] },
      ],
      view: "我們認為通膨小幅回升不至於改變降息方向，但可能讓步調放緩。",
    }),
    S(4, "顯著變動", {
      chart_ids: ["CH-03"],
      table: { columns: ["指數", "11 月", "標準差倍數"], rows: MOVES.map((m) => [m.name, pct(m.ret_1m ?? 0), `+${(m.z ?? 0).toFixed(1)}σ`]), source: SRC },
      facts: [
        { text: "示範全球公債 11 月 +3.0%（+2.0σ），同期 10 年期示範公債殖利率由 4.20% 降至 3.85%。", sources: ["D-GL_GOV-1M", "D-GL_GOV-Z", "MC-04", "N-11-21"] },
        { text: "示範多重資產 11 月 +5.6%（+2.2σ），股債同步上漲；個別原因待觀察。", sources: ["D-MULTI-1M", "D-MULTI-Z"] },
      ],
      view: "",
    }),
    S(5, "資產觀點", {
      facts: [
        { text: "投資等級債：中立 → 加碼；新興股：中立 → 減碼；其他 4 類維持。", sources: fixed ? ["MC-02", "N-11-02", "N-11-09", "D-EM_BOND-1M"] : ["MC-02", "N-11-02", "N-11-12"] },
      ],
      view: "我們認為降息方向確立後，投資等級債的票息具吸引力；新興市場資金流出與貨幣走弱，短期宜降低比重。",
      problems: fixed ? [] : [{ rule_id: "R-RS06", severity: "BLOCK", message: "新興股觀點變更只有 1 個證據" }],
    }),
    S(6, "風險情境", {
      facts: [
        { text: "若重演 2022 股債同跌，標準組合模擬損益 −14.2%。", sources: ["D-STRESS-2022"] },
        { text: "若利率急升 100bp，標準組合模擬損益 −6.1%。", sources: ["D-STRESS-RATE"] },
      ],
      view: "通膨若持續回升使降息中斷，債券與成長股可能同時承壓，宜保留現金部位。",
    }),
    S(7, "理專面談重點", {
      advisor_only: true,
      view: "• 債券：降息循環初期，可跟穩健型客戶談投資等級債的票息，不談保證報酬。\n• 科技股：漲多後波動加大，已重押的客戶可談分批停利。\n• 新興股：本月減碼，持有比重高的客戶提醒集中風險。\n• 一律先確認 KYC 與風險屬性。",
    }),
    S(90, "資料與方法、聲明", {
      section_id: "90", cite_id: "RS-2026-11-90",
      facts: [
        { text: "市場數據：示範市場資料（模擬），基準日 2026-11-30；報酬為月報酬連乘。", sources: ["D-GL_IG-1M"] },
        { text: "顯著變動：本月報酬超過過去 60 個月月報酬 2 個標準差（工程預設）。", sources: ["D-GL_GOV-Z"] },
      ],
      view: "本報告僅供內部參考，不構成任何投資建議；過去績效不代表未來表現。本報告由 AI 輔助撰寫，經研究員審閱、研究主管核定發布。",
    }),
  ];
}

const RULES: [string, string, string][] = [
  ["R-RS01", "數字都找得到出處", "鐵律 25"],
  ["R-RS02", "事實句都有出處", "鐵律 25"],
  ["R-RS03", "資料日期 ≤ 基準日", "示範內規"],
  ["R-RS04", "沒有價位預測", "投顧規則精神（示範內規）"],
  ["R-RS05", "沒有確定性用語", "廣告辦法 5-9"],
  ["R-RS06", "觀點變更有 ≥ 2 個證據", "合理分析基礎及根據"],
  ["R-RS07", "提到的商品在貨架上", "適合度"],
  ["R-RS08", "必要聲明都在", "示範內規"],
  ["R-RS09", "觀點區沒有新數字", "鐵律 25"],
  ["R-RS10", "客戶版白話、無內部用語", "公平待客"],
];
function check(round: number, fails: Partial<Record<string, Omit<RsRuleResult, "rule_id" | "title" | "basis" | "status">>>, edition: "advisor" | "client" = "advisor"): RsCheck {
  const results: RsRuleResult[] = RULES.map(([rule_id, title, basis]) => {
    const f = fails[rule_id];
    return f ? { rule_id, title, basis, status: "fail", ...f } : { rule_id, title, basis, status: "pass", severity: rule_id === "R-RS10" ? "WARN" : "BLOCK", message: "通過", section_id: null, quote: null };
  });
  const failed = results.filter((r) => r.status === "fail");
  return { round, checked_at: now(), edition, results, block_count: failed.filter((r) => r.severity === "BLOCK").length, warn_count: failed.filter((r) => r.severity === "WARN").length };
}

const QUESTIONS: RsReviewQuestion[] = [
  { question_id: "RQ-01", severity: "high", section_id: "05", question: "加碼投資等級債的理由引用降息預期，但示範 CPI 仍高於前值，是否矛盾？", evidence: ["MC-01", "MC-02", "N-11-02"], answer: null, answered_by: null, answered_at: null, resolution: "open" },
  { question_id: "RQ-02", severity: "medium", section_id: "04", question: "多重資產的顯著變動寫「原因待觀察」，能否用股債同漲說明？", evidence: ["D-MULTI-1M", "D-GL_EQ-1M", "D-GL_IG-1M"], answer: null, answered_by: null, answered_at: null, resolution: "open" },
  { question_id: "RQ-03", severity: "medium", section_id: "02", question: "「不宜追高」是否需要附上科技股波動或回撤數字作為依據？", evidence: ["D-TECH-1M"], answer: null, answered_by: null, answered_at: null, resolution: "open" },
  { question_id: "RQ-04", severity: "low", section_id: "06", question: "風險情境只用標準組合，是否加註不同風險屬性的差異？", evidence: ["D-STRESS-2022"], answer: null, answered_by: null, answered_at: null, resolution: "open" },
];

// ---------- 狀態 ----------
const DISCLAIMER = "本報告由 AI 輔助撰寫，事實與數字由程式計算並附出處；觀點由研究員負責，經研究主管核定後發布。";
function blank(report_id: string, title: string, as_of: string): ResearchReport {
  return {
    report_id, title, kind: "monthly", as_of, author: "江研究（RS01）", status: "drafting", status_label: "起草中", locked: false,
    ai_disclaimer: DISCLAIMER, session_id: `mock-${report_id}`, sections: [], client_version: null, facts: {}, news: [], macro: [],
    snapshot: [], moves: [], charts: [], house_view: [], check: null, check_history: [], review_questions: [],
    publish: { requested_by: null, requested_at: null, pending_action: null, published_by: null, published_at: null, kb_doc_id: null },
    gates: { block_count: 0, high_open: 0, compliance_ok: false, can_publish: false, reasons: ["還沒起草"] },
  };
}

function prevReport(): ResearchReport {
  const r = blank("RS-2026-10", "2026 年 10 月市場月報", "2026-10-31");
  return Object.assign(r, {
    status: "published", status_label: "已發布", locked: true,
    sections: [{ section_id: "01", no: 1, key: "highlights", title: "一頁重點", cite_id: "RS-2026-10-01", advisor_only: false, facts: [{ text: "（上月月報，示範用摘要）", sources: [] }], view: "維持股優於債的配置。", chart_ids: [], table: null, updated_by: "agent", problems: [] }],
    publish: { requested_by: "江研究", requested_at: "2026-11-05T10:00:00", pending_action: null, published_by: "孫主管", published_at: "2026-11-05T15:20:00", kb_doc_id: "RS-2026-10" },
    gates: { block_count: 0, high_open: 0, compliance_ok: true, can_publish: false, reasons: [] },
  });
}

const store: Record<string, ResearchReport> = {};
function reset() {
  for (const k of Object.keys(store)) delete store[k];
  store["RS-2026-11"] = blank("RS-2026-11", "2026 年 11 月市場月報", AS_OF);
  store["RS-2026-10"] = prevReport();
}
reset();

const STATUS_LABEL: Record<ResearchReport["status"], string> = { drafting: "起草中", reviewing: "審稿中", pending_compliance: "待法遵", pending_publish: "待發布", published: "已發布" };
function refresh(r: ResearchReport) {
  r.status_label = STATUS_LABEL[r.status];
  const cited = new Set(r.sections.flatMap((s) => s.facts.flatMap((f) => f.sources)).concat(r.house_view.flatMap((h) => h.evidence)));
  r.news.forEach((n) => (n.cited = cited.has(n.news_id)));
  r.macro.forEach((m) => (m.cited = cited.has(m.indicator_id)));
  const block = r.check?.block_count ?? 0;
  const high = r.review_questions.filter((q) => q.severity === "high" && q.resolution === "open").length;
  const cok = r.client_version?.compliance_status === "signed" && r.client_version.conclusion !== "reject";
  const reasons: string[] = [];
  if (!r.sections.length) reasons.push("還沒起草");
  if (block) reasons.push(`規則檢查還有 ${block} 個 BLOCK`);
  if (!r.review_questions.length && r.sections.length) reasons.push("還沒 AI 審稿");
  if (high) reasons.push(`審稿 high 問題還有 ${high} 題沒處理`);
  if (!cok) reasons.push("客戶版還沒經法遵核決");
  r.gates = { block_count: block, high_open: high, compliance_ok: !!cok, can_publish: reasons.length === 0 && r.status !== "published", reasons };
}

function summary(r: ResearchReport): ReportSummary {
  return { report_id: r.report_id, title: r.title, as_of: r.as_of, status: r.status, status_label: r.status_label, block_count: r.check?.block_count ?? null, high_open: r.review_questions.length ? r.gates.high_open : null, compliance_status: r.client_version?.compliance_status ?? "none" };
}

function get(id: string): ResearchReport {
  const r = store[id];
  if (!r) throw new Error(`找不到報告 ${id}`);
  return r;
}

// ---------- 串流小工具 ----------
let callSeq = 1;
function emitter(onEvent: (e: ResearchEvent) => void, r: ResearchReport) {
  const tool = async (name: string, input: Record<string, unknown>, summaryText: string, ms = 350, requires_confirmation = false) => {
    const call_id = `mock-${callSeq++}`;
    onEvent({ type: "tool_call", call_id, tool: name, input, requires_confirmation });
    await sleep(ms);
    onEvent({ type: "tool_result", call_id, tool: name, ok: true, summary: summaryText, result: null });
  };
  const progress = (step: number, label: string, done: boolean) => onEvent({ type: "report_progress", step, label, done });
  const updated = () => {
    refresh(r);
    onEvent({ type: "report_updated", report: clone(r) });
  };
  return { tool, progress, updated };
}

const sec = (r: ResearchReport, id: string) => r.sections.find((s) => s.section_id === id);

export const mockApi: ResearchApi = {
  async list() {
    await sleep(120);
    return Object.values(store).map((r) => (refresh(r), summary(r))).sort((a, b) => b.report_id.localeCompare(a.report_id));
  },
  async get(id) {
    await sleep(80);
    const r = get(id);
    refresh(r);
    return clone(r);
  },
  async create(body) {
    await sleep(150);
    const [y, m] = body.as_of.split("-");
    const id = `RS-${y}-${m}`;
    if (!store[id]) store[id] = blank(id, `${y} 年 ${Number(m)} 月市場月報`, body.as_of);
    return clone(store[id]);
  },
  async patchSection(id, sid, body) {
    await sleep(200);
    const r = get(id);
    const list = r.sections;
    const s = list.find((x) => x.section_id === sid);
    if (!s) throw new Error("找不到段落");
    if (r.locked) throw new Error("報告已發布，不能修改");
    if (body.view !== undefined) s.view = body.view;
    if (body.facts) s.facts = body.facts;
    s.updated_by = "researcher";
    const forecast = /上看|目標價|將漲到|點位/.test(s.view);
    s.problems = forecast ? [{ rule_id: "R-RS04", severity: "BLOCK", message: "價位預測", quote: s.view.match(/上看\S{0,4}|目標價|將漲到|點位/)?.[0] }] : [];
    {
      r.check = check((r.check?.round ?? 0) + 1, forecast ? { "R-RS04": { severity: "BLOCK", message: "觀點區出現價位預測", section_id: sid, quote: s.problems[0]?.quote ?? null } } : {});
      r.check_history.push(r.check);
      // 研究員直接改了審稿題對應的段落 → 那段的題目標為「已改段落」
      r.review_questions.forEach((q) => { if (q.section_id === sid && q.resolution === "open") Object.assign(q, { resolution: "edited", answered_by: "江研究", answered_at: now() }); });
    }
    refresh(r);
    return clone(r);
  },
  async patchHouseView(id, asset, body) {
    await sleep(200);
    const r = get(id);
    const row = r.house_view.find((h) => h.asset === asset);
    if (!row) throw new Error("找不到資產類別");
    const known = new Set([...Object.keys(r.facts), ...r.news.map((n) => n.news_id)]);
    const bad = body.evidence.filter((e) => !known.has(e));
    if (bad.length) throw new Error(`證據 ID 不存在：${bad.join("、")}`);
    Object.assign(row, body, { changed: body.stance !== row.prev, edited_by: "researcher" });
    row.ok = !row.changed || (row.evidence.length >= 2 && !!row.reason.trim());
    row.problem = row.ok ? "" : `觀點變更要有理由與至少 2 個證據（目前 ${row.evidence.length} 個）`;
    const fail = r.house_view.find((h) => !h.ok);
    r.check = check((r.check?.round ?? 0) + 1, fail ? { "R-RS06": { severity: "BLOCK", message: `${fail.name}：${fail.problem}`, section_id: "05", quote: null } } : {});
    r.check_history.push(r.check);
    refresh(r);
    return clone(r);
  },
  async answerQuestion(id, qid, answer) {
    await sleep(200);
    const r = get(id);
    const q = r.review_questions.find((x) => x.question_id === qid);
    if (!q) throw new Error("找不到題目");
    Object.assign(q, { answer, answered_by: "江研究", answered_at: now(), resolution: "answered" });
    refresh(r);
    return clone(r);
  },
  async run(kind, id, onEvent) {
    const r = get(id);
    const { tool, progress, updated } = emitter(onEvent, r);
    onEvent({ type: "turn_start", provider: "mock", model: "示範劇本" });
    if (kind === "draft") {
      if (r.report_id !== "RS-2026-11") {
        onEvent({ type: "error", message: "示範模式只有 RS-2026-11 的劇本" });
        onEvent({ type: "done", status: "error" });
        return;
      }
      Object.assign(r, { sections: [], house_view: [], check: null, check_history: [], review_questions: [], client_version: null });
      progress(1, "市場快照", false);
      await tool("get_market_snapshot", { as_of: AS_OF }, "14 條指數與匯率的 1M／3M／YTD／1Y 報酬、波動、回撤");
      r.snapshot = clone(SNAPSHOT);
      r.facts = buildFacts();
      progress(1, "市場快照", true);
      progress(2, "顯著變動", false);
      await tool("detect_moves", { sigma: 2, lookback_months: 60 }, "顯著變動 2 個：示範多重資產 +2.2σ、示範全球公債 +2.0σ");
      r.moves = clone(MOVES);
      updated();
      progress(2, "顯著變動", true);
      progress(3, "新聞與總經", false);
      await tool("get_news", { month: "2026-11" }, `新聞 ${NEWS.length} 則`);
      await tool("get_macro", {}, `總經 ${MACRO.length} 項`, 250);
      r.news = clone(NEWS);
      r.macro = clone(MACRO);
      updated();
      progress(3, "新聞與總經", true);
      progress(4, "圖表", false);
      for (const c of CHARTS) await tool("make_chart", { chart_id: c.chart_id, title: c.title }, `圖表 ${c.chart_id}`, 220);
      r.charts = clone(CHARTS);
      progress(4, "圖表", true);
      progress(5, "觀點表", false);
      await tool("propose_house_view", { changes: ["ig_bond 中立→加碼", "em_eq 中立→減碼"] }, "2 類變更；新興股證據只有 1 個");
      r.house_view = houseView(["N-11-12"]);
      onEvent({ type: "house_view_updated", report_id: r.report_id, house_view: clone(r.house_view) });
      progress(5, "觀點表", true);
      progress(6, "撰寫", false);
      for (const s of sections(false)) {
        await tool("write_report_section", { section_id: s.section_id, title: s.title }, `已寫「${s.title}」`, 200);
        r.sections.push(s);
        onEvent({ type: "section_updated", report_id: r.report_id, section: clone(s) });
      }
      updated();
      progress(6, "撰寫", true);
      progress(7, "規則檢查", false);
      await tool("check_research", { round: 1 }, "BLOCK 2：R-RS04 價位預測、R-RS06 證據不足", 450);
      r.check = check(1, {
        "R-RS04": { severity: "BLOCK", message: "價位預測：「上看新高」", section_id: "02", quote: "上看新高" },
        "R-RS06": { severity: "BLOCK", message: "新興股 中立→減碼 只有 1 個證據", section_id: "05", quote: null },
      });
      r.check_history.push(r.check);
      onEvent({ type: "check_result", report_id: r.report_id, result: clone(r.check) });
      updated();
      await sleep(900);
      onEvent({ type: "thought", text: "第 2 段有價位預測，刪掉；新興股補資金流向與新興債報酬兩個證據。" });
      await tool("propose_house_view", { asset: "em_equity", evidence: ["N-11-09", "N-11-12", "D-EM_BOND-1M"] }, "新興股證據補到 3 個");
      r.house_view = houseView(["N-11-09", "N-11-12", "D-EM_BOND-1M"]);
      onEvent({ type: "house_view_updated", report_id: r.report_id, house_view: clone(r.house_view) });
      const fixed = sections(true);
      for (const id2 of ["02", "05"]) {
        await tool("write_report_section", { section_id: id2, revise: true }, `已改寫第 ${Number(id2)} 段`, 250);
        const s = fixed.find((x) => x.section_id === id2)!;
        r.sections = r.sections.map((x) => (x.section_id === id2 ? s : x));
        onEvent({ type: "section_updated", report_id: r.report_id, section: clone(s) });
      }
      await tool("check_research", { round: 2 }, "BLOCK 0、WARN 0", 400);
      r.check = check(2, {});
      r.check_history.push(r.check);
      onEvent({ type: "check_result", report_id: r.report_id, result: clone(r.check) });
      progress(7, "規則檢查", true);
      progress(8, "完成", true);
      updated();
      onEvent({ type: "message", text: "草稿完成：規則檢查第 2 輪通過。下一步可以按「AI 審稿」。", citations: [] });
    } else if (kind === "review") {
      progress(1, "讀報告與 facts", false);
      await tool("request_ai_review", { report_id: r.report_id }, "AI 審稿員（唯讀）開始審稿", 700);
      progress(1, "讀報告與 facts", true);
      progress(2, "找可能被質疑的地方", false);
      await sleep(700);
      progress(2, "找可能被質疑的地方", true);
      progress(3, "提出問題", false);
      r.review_questions = clone(QUESTIONS);
      r.status = "reviewing";
      onEvent({ type: "review_questions", report_id: r.report_id, questions: clone(r.review_questions) });
      progress(3, "提出問題", true);
      updated();
      onEvent({ type: "message", text: "AI 審稿員提出 4 題，其中 1 題 high，處理完才能送發布。", citations: [] });
    } else if (kind === "client") {
      progress(1, "產生客戶版", false);
      await tool("make_client_version", { report_id: r.report_id }, "客戶版 5 段：刪除面談話術、改白話、加警語", 600);
      const keep = ["01", "02", "05", "06", "90"];
      const cs = clone(r.sections.filter((s) => keep.includes(s.section_id))).map((s) => {
        if (s.section_id === "02") Object.assign(s, { chart_ids: ["CH-01"], table: null, facts: s.facts.slice(0, 2), view: "近期科技股漲幅較大，價格波動可能加大，投資前請評估自身風險承受度。" });
        if (s.section_id === "05") Object.assign(s, { facts: [], view: "我們調高投資等級債、調低新興市場股票的比重；其他資產維持。" });
        if (s.section_id === "06") Object.assign(s, { facts: s.facts.slice(0, 1) });
        if (s.section_id === "90") Object.assign(s, { view: "本資料僅供參考，不構成投資建議。投資一定有風險，基金投資有賺有賠，申購前應詳閱公開說明書。過去績效不代表未來表現。" });
        return s;
      });
      r.client_version = { sections: cs, disclaimers: ["投資一定有風險，基金投資有賺有賠，申購前應詳閱公開說明書。", "過去績效不代表未來表現。", "本資料由 AI 輔助撰寫，經研究員審閱。"],
        generated_at: now(), compliance_case_id: null, compliance_status: "none", conclusion: null, conclusion_label: "", revised: false, check: check(1, {}, "client") };
      updated();
      progress(1, "產生客戶版", true);
      progress(2, "客戶版規則檢查", false);
      await tool("check_research", { edition: "client" }, "BLOCK 0、WARN 0", 350);
      progress(2, "客戶版規則檢查", true);
      progress(3, "送法遵（流程 C）", false);
      await tool("submit_compliance_review", { source_workflow: "research_report", submitter_dept: "財富管理部投資研究科" }, "已建立法遵案件 CP-006", 500);
      Object.assign(r.client_version, { compliance_case_id: "CP-006", compliance_status: "reviewing" });
      r.status = "pending_compliance";
      updated();
      progress(3, "送法遵（流程 C）", true);
      progress(4, "法遵核決（示範：自動）", false);
      await sleep(1600);
      const one = r.client_version.sections.find((s) => s.section_id === "01");
      if (one) one.view = "降息循環可能已經開始，債券的配置價值浮現；但通膨回升仍需留意。";
      Object.assign(r.client_version, { compliance_status: "signed", conclusion: "conditional", conclusion_label: "修改後同意", revised: true });
      r.status = "pending_publish";
      progress(4, "法遵核決：修改後同意", true);
      updated();
      onEvent({ type: "message", text: "客戶版經法遵核決「修改後同意」，已換成修訂稿。下一步「送主管發布」。", citations: [] });
    } else if (kind === "publish") {
      progress(1, "檢查發布條件", false);
      refresh(r);
      await sleep(300);
      if (!r.gates.can_publish) {
        onEvent({ type: "error", message: `還不能發布：${r.gates.reasons.join("；")}` });
        onEvent({ type: "done", status: "error" });
        return;
      }
      progress(1, "檢查發布條件", true);
      progress(2, "等研究主管確認", false);
      const card = {
        title: "發布月報 RS-2026-11",
        fields: [
          { label: "報告", value: `${r.report_id} ${r.title}` },
          { label: "規則檢查", value: `BLOCK ${r.check?.block_count ?? 0}、WARN ${r.check?.warn_count ?? 0}` },
          { label: "AI 審稿", value: `${r.review_questions.length} 題，high 已處理` },
          { label: "客戶版法遵", value: `${r.client_version?.compliance_case_id}：${r.client_version?.conclusion_label}` },
          { label: "發布後", value: "鎖定；加入知識庫 RS-2026-11；理專首頁公告" },
        ],
        notice: "只有研究主管能按確認",
      };
      const action_id = `mock-act-${callSeq++}`;
      await tool("publish_report", { report_id: r.report_id }, "等待研究主管確認", 200, true);
      r.publish = { ...r.publish, requested_by: "江研究", requested_at: now(), pending_action: { action_id, ...card } };
      onEvent({ type: "confirmation_required", action_id, call_id: "", tool: "publish_report", input: { report_id: r.report_id }, card });
      updated();
      onEvent({ type: "done", status: "awaiting_confirmation" });
      return;
    }
    onEvent({ type: "done", status: "completed" });
  },
  async rewrite(id, sid, instruction, onEvent) {
    const r = get(id);
    const { tool, updated } = emitter(onEvent, r);
    const s = sec(r, sid);
    if (!s) return;
    await tool("write_report_section", { section_id: sid, instruction }, `已重寫「${s.title}」`, 700);
    s.view = s.view ? `${s.view.replace(/。$/, "")}（已依指示調整：${instruction || "語氣更精簡"}）。` : s.view;
    s.updated_by = "agent";
    onEvent({ type: "section_updated", report_id: id, section: clone(s) });
    await tool("check_research", { round: (r.check?.round ?? 0) + 1 }, "BLOCK 0", 300);
    r.check = check((r.check?.round ?? 0) + 1, {});
    r.check_history.push(r.check);
    updated();
    onEvent({ type: "done", status: "completed" });
  },
  async syncCompliance(id) {
    return mockApi.get(id);
  },
  async decide(reportId, approve, _comment, onEvent) {
    const r = Object.values(store).find((x) => x.report_id === reportId && x.publish.pending_action);
    if (!r) throw new Error("確認卡已失效");
    const { tool, updated } = emitter(onEvent, r);
    r.publish.pending_action = null;
    if (!approve) {
      onEvent({ type: "tool_result", call_id: "", tool: "publish_report", ok: false, summary: "研究主管取消發布", result: null, decision: "rejected" });
      updated();
      onEvent({ type: "done", status: "completed" });
      return;
    }
    await tool("publish_report", { report_id: r.report_id, confirmed: true }, "已發布、鎖定、寫稽核", 500);
    await tool("add_to_kb", { doc_id: r.report_id }, `知識庫加入 ${r.report_id}（${r.sections.length} 段）`, 400);
    Object.assign(r, { status: "published", locked: true });
    r.publish = { ...r.publish, published_by: "孫主管", published_at: now(), kb_doc_id: r.report_id };
    updated();
    onEvent({ type: "message", text: `已發布。知識庫多了 ${r.report_id}，理專首頁「最新公告」會出現這份月報。`, citations: [] });
    onEvent({ type: "done", status: "completed" });
  },
  async chat(_sessionId, message, onEvent) {
    onEvent({ type: "turn_start", provider: "mock", model: "示範劇本" });
    await sleep(500);
    const text = /為什麼|理由/.test(message)
      ? "投資等級債改加碼的證據有 3 個：示範政策利率降至 4.25% [MC-02]、央行聲明偏鴿 [N-11-02]、指數 11 月 +3.3% [D-GL_IG-1M]。觀點由研究員決定，這只是整理。"
      : /溫和|改寫|口語/.test(message)
        ? "建議改法：「我們認為短線波動可能加大，可考慮分批布局。」這只是建議，要在段落上按「改觀點」貼上才會生效。"
        : "示範模式的「問 AI」只有固定回覆。可以試試：「為什麼加碼投資等級債？」「幫我把第 2 段觀點改溫和一點」。";
    onEvent({ type: "message", text, citations: [] });
    onEvent({ type: "done", status: "completed" });
  },
};

/** 給頁面「重置示範」按鈕用 */
export function resetMock() {
  reset();
}
