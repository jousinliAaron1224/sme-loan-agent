// ?demo=1 才用的假資料（照 types.ts；全部虛構）：給前端在後端還沒好時看畫面、走 demo 腳本。
// 合併後主代理用真後端驗收；這裡不影響正式流程。
import type { Citation, UploadInfo } from "../types";
import type { CpClient, OnEvent } from "./cpApi";
import { CpError } from "./cpApi";
import type { Conclusion, CpFinding, CpOpinion, CpVersion, Notice, Obligation, RegUpdate, ReviewCase, VersionDiff } from "./types";

const TODAY = "2026-12-04";
const LABEL: Record<Conclusion, string> = { approve: "同意", conditional: "修改後同意", reject: "不同意" };
const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));
const clone = <T,>(v: T): T => JSON.parse(JSON.stringify(v)) as T;

function opinion(p: Partial<CpOpinion> = {}): CpOpinion {
  const o: CpOpinion = {
    suggested: null, chosen: null, comment: "", summary: "", block_count: 0, warn_count: 0,
    reviewer: "", signed_by: "", signed_at: "", suggested_label: "", chosen_label: "", ...p,
  };
  o.suggested_label = o.suggested ? LABEL[o.suggested] : "";
  o.chosen_label = o.chosen ? LABEL[o.chosen] : "";
  return o;
}

function finding(p: Partial<CpFinding> & Pick<CpFinding, "finding_id" | "severity" | "page" | "quote" | "message">): CpFinding {
  return {
    source: "rule", basis: [], rule_id: null, category: null, explanation: "", suggestion: "", recheck: {},
    decision: "pending", decision_text: "", reason: "", version: 1, ...p,
  };
}

function version(no: number, source: CpVersion["source"], pages: string[], note = ""): CpVersion {
  return { no, source, pages, created_at: `${TODAY}T09:${10 + no}:00`, note, file_id: null };
}

const CP001_PAGES = [
  "示範全球投資等級債券基金\n月月領息 年化配息率 6%\n投資等級債 穩穩領息 本金不受影響\n全市場最佳債券基金，升息降息都不怕\n台幣計價、RR1 低風險，適合保守型投資人",
  "過去 3 年績效 +18%\n洽詢專線：0800-000-000（示範銀行客服）\n本文件為虛構示範資料",
];

const CP001_FINDINGS: CpFinding[] = [
  finding({ finding_id: "F-CP001-01", rule_id: "R-CP01", severity: "BLOCK", page: 1, quote: "本金不受影響",
    message: "保本用語，讓人誤信本金不會虧損", basis: ["KB-REG-08-03", "KB-POL-06-04"],
    explanation: "廣告辦法第 5 條第 9 款：不得有保證本金、保證獲利之表示。禁用語清單命中「本金不受影響」。",
    suggestion: "本基金不保證本金，投資人可能損失部分本金", recheck: { status: "ok", rules: [] } }),
  finding({ finding_id: "F-CP001-02", rule_id: "R-CP08", severity: "BLOCK", page: 1, quote: "台幣計價、RR1 低風險",
    message: "幣別與風險等級跟貨架不符（貨架：美元計價、RR2）", basis: ["KB-REG-08-02", "KB-PROD-WP004-01"],
    explanation: "貨架 WP-004 為美元計價、風險等級 RR2；文件寫台幣計價、RR1，違反廣告內容應真實。",
    suggestion: "美元計價、RR2 中低風險", recheck: { status: "ok", rules: [] } }),
  finding({ finding_id: "F-CP001-03", rule_id: "R-CP04", severity: "BLOCK", page: 1, quote: "示範全球投資等級債券基金",
    message: "配息可能由本金支付，名稱後方缺配息來源警語", basis: ["KB-REG-10-02", "KB-POL-06-03"],
    explanation: "投信投顧公會規範：配息來源可能為本金的基金，應於名稱後方標示。",
    suggestion: "示範全球投資等級債券基金（本基金之配息來源可能為本金）", recheck: { status: "ok", rules: [] } }),
  finding({ finding_id: "F-CP001-04", rule_id: "R-CP03", severity: "BLOCK", page: 2, quote: "",
    message: "缺基金必要警語「以往之經理績效不保證最低投資收益」", basis: ["KB-POL-06-03", "KB-REG-10-01"],
    explanation: "示範內規 KB-POL-06 必要警語表（基金）第 1 句缺漏。",
    suggestion: "以往之經理績效不保證基金之最低投資收益；投資人申購前應詳閱公開說明書。", recheck: { status: "ok", rules: [] } }),
  finding({ finding_id: "F-CP001-05", rule_id: "R-CP02", severity: "WARN", page: 1, quote: "全市場最佳債券基金",
    message: "最高級用語沒有出處與資料日期", basis: ["KB-REG-08-02"],
    explanation: "廣告辦法第 5 條第 6 款：誇大不實；「最佳」需附出處與資料日期。",
    suggestion: "精選投資等級債券基金", recheck: { status: "ok", rules: [] } }),
  finding({ finding_id: "F-CP001-06", rule_id: "R-CP05", severity: "WARN", page: 2, quote: "過去 3 年績效 +18%",
    message: "歷史績效沒有期間、來源與計算基準", basis: ["KB-REG-08-01"],
    explanation: "廣告辦法第 4 條：引用績效應載明期間、資料來源與計算基準。",
    suggestion: "過去績效（期間、來源待送審單位補充）", recheck: { status: "fail", rules: ["R-CP05"] } }),
  finding({ finding_id: "F-CP001-07", source: "ai", category: "misleading", severity: "WARN", page: 1, quote: "升息降息都不怕",
    message: "讓人以為不受利率影響", basis: ["KB-REG-08-02"],
    explanation: "債券價格會受利率變動影響；此句可能使投資人誤解風險（廣告辦法第 5 條第 2 款）。",
    suggestion: "利率變動可能影響債券價格", recheck: { status: "ok", rules: [] } }),
];

function baseCases(): ReviewCase[] {
  const common = { source_workflow: "manual", doc_type_by: "rule" as const, unverified: [], locked: false, session_id: "", handled: 0, block_count: 0, warn_count: 0, version_no: 1, products: [] as string[], product_check: [] as ReviewCase["product_check"] };
  const raw: ReviewCase[] = [
    {
      ...common, case_id: "CP-001", title: "基金 DM：示範全球投資等級債券基金", doc_type: "fund", submitter_dept: "財富管理部", purpose: "DM",
      submitted_on: "2026-12-01", file: "基金DM_示範全球投資等級債券基金.pdf", file_kind: "pdf", status: "pending", products: ["WP-004"],
      versions: [version(1, "sample", CP001_PAGES)], findings: [], warnings_check: [], product_check: [], opinion: opinion(), version_no: 1,
    },
    {
      ...common, case_id: "CP-002", title: "社群貼文：美債 ETF", doc_type: "fund", submitter_dept: "數位金融部", purpose: "社群",
      submitted_on: "2026-12-02", file: "社群貼文_美債ETF.png", file_kind: "image", status: "ai_done", products: [], session_id: "demo-cp002",
      versions: [version(1, "sample", ["買美債虧損的可能性是零，只要放夠久，光領息就回本！\n#示範美國公債 ETF 熱賣中\n示範銀行數位金融部"])],
      findings: [
        finding({ finding_id: "F-CP002-01", source: "ai", category: "implied_guarantee", severity: "BLOCK", page: 1, quote: "買美債虧損的可能性是零",
          message: "隱含保證不會虧損", basis: ["KB-REG-08-03", "KB-CASE-01-01"],
          explanation: "規則沒抓到（不在禁用語清單）；AI 判讀為隱含保證，原文與依據經程式驗證。類似裁罰案例：KB-CASE-01。",
          suggestion: "美債價格會隨利率波動，投資可能產生虧損", recheck: { status: "ok", rules: [] } }),
        finding({ finding_id: "F-CP002-02", rule_id: "R-CP09", severity: "BLOCK", page: 1, quote: "示範美國公債 ETF",
          message: "宣傳的商品不在本行貨架", basis: ["KB-REG-08-03"], explanation: "貨架上沒有核准上架的「示範美國公債 ETF」。",
          suggestion: "（移除商品名稱，或先完成上架程序）", recheck: { status: "ok", rules: [] } }),
      ],
      unverified: [{ quote: "穩穩賺", explanation: "疑似誇大用語", error: "原文片段在文件裡找不到" }],
      warnings_check: [{ text: "投資一定有風險，基金投資有賺有賠", ok: false, rule_id: "R-CP03" }],
      product_check: [{ product_id: "—", field: "上架狀態", doc_value: "示範美國公債 ETF", shelf_value: "貨架沒有", ok: false }],
      opinion: opinion({ suggested: "reject", summary: "貼文隱含保證不會虧損，且宣傳未上架商品，建議不同意。", block_count: 2 }),
    },
    {
      ...common, case_id: "CP-003", title: "信用卡新戶活動海報", doc_type: "credit_card", submitter_dept: "信用卡處", purpose: "海報",
      submitted_on: "2026-11-28", file: "信用卡新戶活動海報.pdf", file_kind: "pdf", status: "signed", locked: true, session_id: "demo-cp003",
      versions: [version(1, "sample", ["新戶首刷禮 最高 10% 回饋\n活動期間 2026/12/1～2027/2/28，回饋上限 500 元\n謹慎理財 信用至上\n循環信用年利率 6.75%～15%\n客服 0800-000-000；金融消費評議中心 0800-789-885"])],
      findings: [],
      warnings_check: [{ text: "謹慎理財 信用至上", ok: true, rule_id: "R-CP12" }, { text: "循環信用年利率區間", ok: true, rule_id: "R-CP12" }],
      opinion: opinion({ suggested: "approve", chosen: "approve", comment: "條件揭露完整。", summary: "未發現違反事項。", reviewer: "吳法遵（虛構）", signed_by: "許主管（虛構）", signed_at: "2026-11-29T15:00:00" }),
    },
  ];
  return raw.map(recount);
}

function recount(c: ReviewCase): ReviewCase {
  const cur = c.findings.filter((f) => f.version === c.version_no);
  c.block_count = cur.filter((f) => f.severity === "BLOCK" && f.decision !== "reject").length;
  c.warn_count = cur.filter((f) => f.severity === "WARN" && f.decision !== "reject").length;
  c.handled = cur.filter((f) => f.decision !== "pending").length;
  c.opinion.block_count = c.block_count;
  c.opinion.warn_count = c.warn_count;
  return c;
}

function suggestConclusion(fs: CpFinding[]): Conclusion {
  const left = fs.filter((f) => f.decision === "pending" || (f.decision !== "reject" && f.recheck.status === "fail"));
  if (left.some((f) => f.severity === "BLOCK")) return "reject";
  if (left.some((f) => f.severity === "WARN")) return "conditional";
  return "approve";
}

// ---------- 法規異動 ----------
const RF02_TEXT = [
  "金融業運用代理 AI 安全諮詢文件（2026-10-13）",
  "一、金融機構應依代理 AI 之自主程度與影響範圍，區分 L1 至 L4 風險等級，並依等級採取對應控管。",
  "二、代理 AI 執行之每一動作應留存紀錄，確保可觀測、可回溯。",
  "三、涉及客戶資產或交易之動作，應設置人工確認或限額，確保可限制、可阻斷。",
  "四、應建立代理 AI 異常時之停用與回復程序，確保可復原。",
  "五、使用外部模型服務時，應評估資料保護與委外風險。",
  "六、應指定專責單位定期檢視代理 AI 之使用情形並向董事會報告。",
].join("\n");

const RF01_TEXT = [
  "投信投顧公會修正基金廣告警語規範（模擬改寫）",
  "一、基金之配息來源可能為本金者，應於基金名稱後方以括號標示「本基金之配息來源可能為本金」。",
  "二、非投資等級債券基金應於名稱後方標示「本基金主要係投資於非投資等級之高風險債券」。",
  "三、銷售機構應於修正生效後三個月內完成既有宣傳資料之檢視與更新。",
].join("\n");

function ob(regId: string, n: number, article: string, quote: string, summary: string, coverage: Obligation["coverage"], owner: string,
  refs: string[], reason: string, amendment: Obligation["amendment"] = {}): Obligation {
  return { ob_id: `OB-${regId.replace("-", "")}-${String(n).padStart(2, "0")}`, reg_id: regId, article, quote, summary,
    candidates: refs, policy_refs: refs, coverage, reason, owner_dept: owner, amendment, edited_by_human: false };
}

const RESULTS: Record<string, Pick<RegUpdate, "obligations" | "affected_products" | "summary" | "impact">> = {
  "RF-01": {
    impact: "中",
    summary: "配息來源可能為本金、非投資等級債兩類基金要在名稱後方加警語（一、二）；既有文宣三個月內更新（三）。",
    obligations: [
      ob("RF-01", 1, "一", "基金之配息來源可能為本金者，應於基金名稱後方以括號標示", "配息可能來自本金的基金，名稱後方加警語", "partial", "財富管理部",
        ["KB-POL-06-03"], "必要警語表有配息警語，但沒規定放在名稱後方",
        { original: "基金文宣應揭露配息來源。", proposed: "建議：基金文宣應於基金名稱後方以括號標示「本基金之配息來源可能為本金」。" }),
      ob("RF-01", 2, "二", "非投資等級債券基金應於名稱後方標示", "非投資等級債基金名稱後方加風險警語", "missing", "行銷企劃部",
        ["KB-POL-06-03"], "必要警語表沒有非投資等級債這一句",
        { added: "建議新增：非投資等級債券基金應於名稱後方標示「本基金主要係投資於非投資等級之高風險債券」。" }),
      ob("RF-01", 3, "三", "銷售機構應於修正生效後三個月內完成既有宣傳資料之檢視與更新", "三個月內檢視既有文宣", "partial", "行銷企劃部",
        ["KB-POL-07-02"], "有內規修訂期限，沒有既有文宣回溯檢視",
        { original: "法規異動後 30 日內修訂內規。", proposed: "建議：法規異動後 30 日內修訂內規，並於生效後三個月內完成既有宣傳資料檢視。" }),
    ],
    affected_products: [
      { product_id: "WP-004", name: "示範全球投資等級債券基金", reason: "may_pay_from_capital = true" },
      { product_id: "WP-007", name: "示範全球非投資等級債券基金", reason: "may_pay_from_capital = true；非投資等級債" },
      { product_id: "WP-009", name: "示範新興市場高收益債券基金（後收型）", reason: "may_pay_from_capital = true" },
    ],
  },
  "RF-02": {
    impact: "高",
    summary: "代理 AI 要分 L1～L4 控管（一），動作留紀錄（二）、可阻斷（三）、可復原（四），外部模型評估（五），專責單位定期報告（六）。",
    obligations: [
      ob("RF-02", 1, "一", "區分 L1 至 L4 風險等級，並依等級採取對應控管", "代理 AI 依 L1～L4 分級控管", "missing", "資訊處",
        ["KB-POL-08-01"], "本行只有「使用前申請」，沒有分級", { added: "建議新增第三條：代理 AI 依自主程度與影響範圍分 L1～L4，各級控管如附表。" }),
      ob("RF-02", 2, "二", "每一動作應留存紀錄，確保可觀測、可回溯", "代理 AI 每個動作留紀錄", "partial", "資訊處",
        ["KB-POL-08-02"], "有保密規定，沒有動作紀錄", { original: "使用 AI 應遵守資料保密。", proposed: "建議：使用 AI 應遵守資料保密，代理 AI 之每一動作應留存紀錄至少五年。" }),
      ob("RF-02", 3, "三", "應設置人工確認或限額，確保可限制、可阻斷", "涉及資產的動作要人工確認或限額", "partial", "風險管理部",
        ["KB-POL-08-02"], "只規定使用申請，沒有交易確認", { original: "AI 工具使用前應申請核准。", proposed: "建議：AI 工具使用前應申請核准；涉及客戶資產之動作應經人工確認。" }),
      ob("RF-02", 4, "四", "應建立代理 AI 異常時之停用與回復程序", "建立停用與回復程序", "missing", "資訊處",
        ["KB-POL-08-01"], "沒有停用與回復程序", { added: "建議新增：代理 AI 異常時，資訊處得立即停用並依回復程序處理。" }),
      ob("RF-02", 5, "五", "使用外部模型服務時，應評估資料保護與委外風險", "外部模型要評估資料保護", "covered", "資訊處",
        ["KB-POL-08-02"], "資料保密條文已涵蓋"),
      ob("RF-02", 6, "六", "應指定專責單位定期檢視代理 AI 之使用情形並向董事會報告", "專責單位定期向董事會報告", "missing", "法令遵循處",
        ["KB-POL-07-03"], "沒有指定專責單位", { added: "建議新增：法令遵循處每半年檢視代理 AI 使用情形並向董事會報告。" }),
    ],
    affected_products: [],
  },
};

function baseRegs(): RegUpdate[] {
  const r = (reg_id: string, source: string, title: string, date: string, full_text: string, url = ""): RegUpdate => ({
    reg_id, source, title, date, full_text, url, is_mock: true, status: "new", impact: null, obligations: [], affected_products: [],
    summary: "", session_id: "", coverage_stats: { covered: 0, partial: 0, missing: 0 },
  });
  return [
    r("RF-01", "公會", "基金名稱後方警語調整（配息來源、非投資等級債）", "2026-11-20", RF01_TEXT),
    r("RF-02", "金管會", "金融業運用代理 AI 安全諮詢文件", "2026-10-13", RF02_TEXT),
    r("RF-03", "草案預告", "（虛構）高齡客戶財富管理保護規定草案", "2026-11-25", "（虛構）銀行辦理財富管理業務，對 65 歲以上客戶應加強說明與錄音。"),
    r("RF-04", "函令", "（虛構）存款類廣告利率表示方式函釋", "2026-11-18", "（虛構）存款廣告之利率應以年利率表示，並載明計息方式。"),
    r("RF-05", "裁罰", "投信網路宣傳「買美債虧損的可能性是零」遭罰", "2025-08-14", "投信於網路留言稱買美債虧損的可能性是零，核處罰鍰新臺幣 60 萬元。"),
    r("RF-06", "新聞稿", "（虛構）提醒金融業社群行銷注意事項", "2026-11-10", "（虛構）金融業於社群平台行銷，應注意廣告真實與風險揭露。"),
  ];
}

function stats(reg: RegUpdate): RegUpdate {
  const cov = reg.obligations.map((o) => o.coverage);
  reg.coverage_stats = { covered: cov.filter((c) => c === "covered").length, partial: cov.filter((c) => c === "partial").length, missing: cov.filter((c) => c === "missing").length };
  return reg;
}

const PASSAGES: Record<string, { title: string; section: string; text: string }> = {
  "KB-REG-08-01": { title: "金融服務業廣告辦法重點", section: "第 4 條 廣告內容", text: "廣告應真實，引用績效應載明期間、資料來源與計算基準，並衡平揭露風險。（法規摘要，示範）" },
  "KB-REG-08-02": { title: "金融服務業廣告辦法重點", section: "第 5 條 禁止行為（一）", text: "不得有虛偽、詐欺、隱匿或其他足致他人誤信之情事；不得誇大不實。（法規摘要，示範）" },
  "KB-REG-08-03": { title: "金融服務業廣告辦法重點", section: "第 5 條 禁止行為（二）", text: "不得有保證本金、保證獲利之表示；不得宣傳未經核准之商品。（法規摘要，示範）" },
  "KB-POL-06-03": { title: "示範銀行宣傳資料製作及審核作業要點", section: "必要警語表", text: "基金：以往之經理績效不保證最低投資收益；配息來源可能為本金者應於名稱後方標示。（示範內規）" },
  "KB-POL-06-04": { title: "示範銀行宣傳資料製作及審核作業要點", section: "禁用與限制用語", text: "保本、保證獲利、本金不受影響、穩賺、零風險等用語不得使用。（示範內規）" },
  "KB-CASE-01-01": { title: "裁罰案例：買美債虧損的可能性是零", section: "案情摘要", text: "投信於網路留言稱「買美債虧損的可能性是零」，遭核處罰鍰 60 萬元。（案例摘要）" },
};

// ---------- 假的 client ----------
export function mockClient(getView: () => string): CpClient {
  let cases = baseCases();
  let regs = baseRegs();
  let notices: Notice[] = [];
  const actions = new Map<string, { kind: "submit" | "notice"; id: string; conclusion?: Conclusion; comment?: string }>();
  let seq = 1;

  const findCase = (id: string) => {
    const c = cases.find((x) => x.case_id === id);
    if (!c) throw new CpError(`沒有這個案件：${id}`, 404);
    return c;
  };
  const findReg = (id: string) => {
    const r = regs.find((x) => x.reg_id === id);
    if (!r) throw new CpError(`沒有這則法規：${id}`, 404);
    return r;
  };
  const progress = async (on: OnEvent, labels: string[], each: (i: number) => void | Promise<void>) => {
    on({ type: "turn_start", provider: "mock", model: "demo" });
    for (let i = 0; i < labels.length; i++) {
      on({ type: "review_progress", step: i + 1, label: labels[i], done: false });
      await sleep(380);
      await each(i + 1);
      on({ type: "review_progress", step: i + 1, label: labels[i], done: true });
    }
  };

  return {
    demo: true,
    health: async () => ({ llm_provider: "mock", model: "demo", llm_error: null, as_of: "2026-11-30" }),
    reset: async () => {
      cases = baseCases();
      regs = baseRegs();
      notices = [];
    },
    cases: async () => clone(cases),
    getCase: async (id) => clone(findCase(id)),
    create: async (body) => {
      const no = `CP-${String(cases.length + 1).padStart(3, "0")}`;
      const pages = (body.text ?? "（示範模式：上傳的檔案以這段文字代替）").split("\f");
      const c: ReviewCase = recount({
        ...clone(cases[0]), case_id: no, title: body.title, doc_type: body.doc_type ?? "other", submitter_dept: body.submitter_dept, purpose: body.purpose,
        submitted_on: TODAY, file: body.file_id ?? "", file_kind: "text", status: "pending", products: [], versions: [version(1, body.text ? "paste" : "upload", pages)],
        findings: [], unverified: [], warnings_check: [], product_check: [], opinion: opinion(), locked: false, session_id: "", version_no: 1,
      });
      cases = [...cases, c];
      return clone(c);
    },
    upload: async (file) => ({ file_id: `demo-${Date.now()}`, filename: file.name, kind: file.type.includes("pdf") ? "pdf" : "image", size: file.size, url: "", duration_seconds: null, notice: "示範模式" } as UploadInfo),
    decide: async (caseId, fid, body) => {
      const c = findCase(caseId);
      if (c.locked) throw new CpError("已核決，不能再改", 409);
      if (body.decision === "reject" && !body.reason?.trim()) throw new CpError("不採納要寫理由", 400);
      const f = c.findings.find((x) => x.finding_id === fid);
      if (!f) throw new CpError("沒有這個發現", 404);
      f.decision = body.decision;
      f.decision_text = body.decision === "edit" ? body.text ?? "" : "";
      f.reason = body.decision === "reject" ? body.reason ?? "" : "";
      if (body.decision === "edit") f.recheck = /保本|不受影響|穩賺|零風險|最佳/.test(f.decision_text) ? { status: "fail", rules: ["R-CP01"] } : { status: "ok", rules: [] };
      c.opinion = opinion({ ...c.opinion, suggested: suggestConclusion(c.findings.filter((x) => x.version === c.version_no)) });
      return clone(recount(c));
    },
    revise: async (caseId) => {
      const c = findCase(caseId);
      const cur = c.versions[c.versions.length - 1];
      const pages = [...cur.pages];
      const now = c.findings.filter((f) => f.version === cur.no);
      const next: CpFinding[] = [];
      for (const f of now) {
        const text = f.decision === "edit" ? f.decision_text : f.decision === "accept" ? f.suggestion : "";
        if (text) {
          const i = Math.max(0, f.page - 1);
          if (f.quote && pages[i]?.includes(f.quote)) pages[i] = pages[i].replace(f.quote, text);
          else pages[pages.length - 1] += `\n${text}`;
          if (f.recheck.status === "fail") next.push({ ...f, finding_id: `${f.finding_id}-v${cur.no + 1}`, quote: text, message: "績效期間與來源仍待補", suggestion: "", recheck: {}, decision: "pending", decision_text: "", reason: "", version: cur.no + 1 });
        } else if (f.decision === "pending") {
          next.push({ ...f, finding_id: `${f.finding_id}-v${cur.no + 1}`, version: cur.no + 1 });
        }
      }
      c.versions.push(version(cur.no + 1, "revise", pages, "採納的建議已套入"));
      c.version_no = cur.no + 1;
      c.findings.push(...next);
      c.opinion = opinion({ ...c.opinion, suggested: suggestConclusion(next) });
      c.status = "ai_done";
      return clone(recount(c));
    },
    diff: async (caseId, from, to): Promise<VersionDiff> => {
      const c = findCase(caseId);
      const a = c.versions.find((v) => v.no === from)?.pages ?? [];
      const b = c.versions.find((v) => v.no === to)?.pages ?? [];
      const pages = Array.from({ length: Math.max(a.length, b.length) }, (_, i) => ({ page: i + 1, ops: lineDiff(a[i] ?? "", b[i] ?? "") }));
      return { from, to, pages };
    },
    run: async (caseId, on) => {
      const c = findCase(caseId);
      if (c.locked) throw new CpError("已核決，不能重跑", 409);
      const labels = ["擷取文字", "分類與商品", "程式規則", "查依據", "AI 判讀", "建議改法", "建議結論"];
      c.findings = c.findings.filter((f) => f.version !== c.version_no);
      c.session_id = c.session_id || `demo-${c.case_id}`;
      const src = caseId === "CP-001" ? clone(CP001_FINDINGS) : [];
      await progress(on, labels, async (step) => {
        const add = (pred: (f: CpFinding) => boolean) =>
          src.filter(pred).forEach((f) => {
            f.version = c.version_no;
            c.findings.push(f);
            on({ type: "finding_added", finding: clone(f) });
          });
        const tool = (name: string, summary: string) => {
          const id = `call-${seq++}`;
          on({ type: "tool_call", call_id: id, tool: name, input: { case_id: caseId }, requires_confirmation: false });
          on({ type: "tool_result", call_id: id, tool: name, ok: true, summary, result: {} });
        };
        if (step === 1) tool("extract_text", `${c.versions[c.versions.length - 1].pages.length} 頁`);
        if (step === 2) { tool("classify_document", "基金；WP-004"); tool("check_product_facts", "幣別、風險等級不符"); add((f) => f.rule_id === "R-CP08"); }
        if (step === 3) { tool("run_ad_rules", "R-CP01、R-CP03、R-CP04 BLOCK；R-CP02、R-CP05 WARN"); add((f) => f.source === "rule" && f.rule_id !== "R-CP08"); }
        if (step === 4) tool("search_bank_docs", "KB-REG-08、KB-POL-06");
        if (step === 5) { tool("add_finding", caseId === "CP-001" ? "已驗證 1 條" : "示範模式：AI 判讀未執行"); add((f) => f.source === "ai"); }
        if (step === 6) tool("suggest_rewrite", "✓ 已複檢");
        if (step === 7) {
          tool("compose_opinion", "建議結論已算出");
          c.status = "ai_done";
          c.warnings_check = caseId === "CP-001"
            ? [{ text: "以往之經理績效不保證最低投資收益", ok: false, rule_id: "R-CP03" }, { text: "基金名稱後方：配息來源可能為本金", ok: false, rule_id: "R-CP04" }, { text: "投資一定有風險，基金投資有賺有賠", ok: true, rule_id: "R-CP03" }]
            : c.warnings_check;
          c.product_check = caseId === "CP-001"
            ? [{ product_id: "WP-004", field: "計價幣別", doc_value: "台幣", shelf_value: "美元", ok: false }, { product_id: "WP-004", field: "風險等級", doc_value: "RR1", shelf_value: "RR2", ok: false }, { product_id: "WP-004", field: "配息頻率", doc_value: "月配", shelf_value: "月配", ok: true }]
            : c.product_check;
          c.opinion = opinion({ ...c.opinion, suggested: suggestConclusion(c.findings.filter((f) => f.version === c.version_no)),
            summary: caseId === "CP-001" ? "有保本用語、商品資料不符與必要警語缺漏共 4 項 BLOCK，建議退回修改。" : "未發現違反事項（示範模式）。" });
          on({ type: "opinion_updated", case: clone(recount(c)) });
          on({ type: "message", text: "AI 初審完成，請逐條處理。", citations: [] });
        }
      });
      on({ type: "done", status: "completed" });
    },
    submit: async (caseId, body, on) => {
      const c = findCase(caseId);
      if (c.locked) throw new CpError("已核決", 409);
      const conclusion = body.conclusion as Conclusion;
      c.opinion = opinion({ ...c.opinion, chosen: conclusion, comment: body.comment, reviewer: c.opinion.reviewer || "吳法遵（虛構）" });
      c.status = "awaiting_sign";
      c.session_id = c.session_id || `demo-${c.case_id}`;
      const id = `act-${seq++}`;
      actions.set(id, { kind: "submit", id: caseId, conclusion, comment: body.comment });
      const rejected = c.findings.filter((f) => f.version === c.version_no && f.decision === "reject");
      on({ type: "tool_call", call_id: id, tool: "submit_opinion", input: { case_id: caseId, conclusion }, requires_confirmation: true });
      on({ type: "confirmation_required", action_id: id, call_id: id, tool: "submit_opinion", input: {}, card: {
        title: "法遵審查意見書：送主管核決",
        fields: [
          { label: "案號", value: `${c.case_id}（v${c.version_no}）` }, { label: "文件", value: c.title },
          { label: "結論", value: LABEL[conclusion] }, { label: "BLOCK／WARN", value: `${c.block_count}／${c.warn_count}` },
          { label: "不採納", value: rejected.length ? rejected.map((f) => `${f.finding_id}：${f.reason}`).join("；") : "無" },
        ],
        notice: "只有法遵主管能按確認；確認後意見書生效並鎖定。",
      } });
      on({ type: "done", status: "awaiting_confirmation" });
    },
    regs: async () => clone(regs),
    getReg: async (id) => clone(findReg(id)),
    addReg: async (body) => {
      const r: RegUpdate = { ...baseRegs()[5], reg_id: `RF-${String(regs.length + 1).padStart(2, "0")}`, source: body.source, title: body.title,
        date: body.date || TODAY, full_text: body.full_text ?? "（示範模式：上傳的檔案以這段文字代替）", url: "" };
      regs = [r, ...regs];
      return clone(r);
    },
    patchOb: async (regId, obId, body) => {
      const r = findReg(regId);
      const o = r.obligations.find((x) => x.ob_id === obId);
      if (!o) throw new CpError("沒有這條義務", 404);
      if (body.coverage) o.coverage = body.coverage as Obligation["coverage"];
      if (body.owner_dept) o.owner_dept = body.owner_dept;
      if (body.amendment) o.amendment = { ...o.amendment, ...body.amendment };
      o.edited_by_human = true;
      return clone(stats(r));
    },
    regRun: async (regId, on) => {
      const r = findReg(regId);
      const res = RESULTS[regId];
      r.session_id = r.session_id || `demo-${regId}`;
      await progress(on, ["讀法規", "拆義務", "找內規", "比對", "影響範圍", "修訂建議"], (step) => {
        if (!res) {
          if (step === 6) { r.summary = "示範模式：未分析"; on({ type: "message", text: "示範模式：這則法規沒有劇本，未分析。", citations: [] }); }
          return;
        }
        if (step === 2) {
          r.obligations = clone(res.obligations).map((o) => ({ ...o, coverage: null, policy_refs: [], amendment: {} }));
          on({ type: "obligations_updated", reg: clone(stats(r)) });
        }
        if (step === 4) {
          r.obligations = r.obligations.map((o, i) => ({ ...o, coverage: res.obligations[i].coverage, policy_refs: res.obligations[i].policy_refs, reason: res.obligations[i].reason }));
          r.impact = res.impact;
          on({ type: "coverage_updated", reg: clone(stats(r)) });
        }
        if (step === 5) { r.affected_products = clone(res.affected_products); on({ type: "coverage_updated", reg: clone(stats(r)) }); }
        if (step === 6) {
          r.obligations = r.obligations.map((o, i) => ({ ...o, amendment: clone(res.obligations[i].amendment) }));
          r.summary = res.summary;
          r.status = "analyzed";
          on({ type: "coverage_updated", reg: clone(stats(r)) });
        }
      });
      on({ type: "done", status: "completed" });
    },
    notice: async (regId, on) => {
      const r = findReg(regId);
      const id = `act-${seq++}`;
      actions.set(id, { kind: "notice", id: regId });
      const depts = [...new Set(r.obligations.filter((o) => o.coverage !== "covered").map((o) => o.owner_dept))];
      on({ type: "confirmation_required", action_id: id, call_id: id, tool: "create_notice", input: {}, card: {
        title: "法規異動通報單：發給負責單位",
        fields: [
          { label: "法規", value: `${r.reg_id} ${r.title}` }, { label: "義務", value: `${r.obligations.length} 條（未涵蓋 ${r.coverage_stats.missing}）` },
          { label: "負責單位", value: depts.join("、") || "—" }, { label: "期限", value: "2026-12-30（as_of＋30 天）" },
        ],
        notice: "只有法遵主管能按確認；確認後各單位待辦 +1。",
      } });
      on({ type: "done", status: "awaiting_confirmation" });
    },
    notices: async () => clone(notices),
    action: async (actionId, _sid, approve, on) => {
      const a = actions.get(actionId);
      if (!a) throw new CpError("這張確認卡已失效", 404);
      if (!approve) {
        actions.delete(actionId);
        if (a.kind === "submit") { const c = findCase(a.id); c.status = "ai_done"; }
        on({ type: "message", text: "已取消。", citations: [] });
        on({ type: "done", status: "completed" });
        return;
      }
      if (getView() === "advisor") throw new CpError("需要法遵主管核決", 403);
      actions.delete(actionId);
      if (a.kind === "submit") {
        const c = findCase(a.id);
        c.status = "signed";
        c.locked = true;
        c.opinion = opinion({ ...c.opinion, signed_by: "許主管（虛構）", signed_at: `${TODAY}T16:00:00` });
        on({ type: "tool_result", call_id: actionId, tool: "submit_opinion", ok: true, summary: `已核決：${c.opinion.chosen_label}`, result: {} });
      } else {
        const r = findReg(a.id);
        r.status = "noticed";
        const by = new Map<string, string[]>();
        r.obligations.filter((o) => o.coverage !== "covered").forEach((o) => by.set(o.owner_dept, [...(by.get(o.owner_dept) ?? []), o.ob_id]));
        notices = [...notices, { notice_id: `RN-${r.reg_id.replace("-", "")}-01`, reg_id: r.reg_id, title: r.title, created_at: TODAY, officer: "吳法遵（虛構）",
          signed_by: "許主管（虛構）", items: [...by].map(([dept, ob_ids]) => ({ dept, due: "2026-12-30", ob_ids })) }];
        on({ type: "tool_result", call_id: actionId, tool: "create_notice", ok: true, summary: "通報單已發出", result: {} });
      }
      on({ type: "done", status: "completed" });
    },
    chat: async (_sid, message, on) => {
      on({ type: "turn_start", provider: "mock", model: "demo" });
      await sleep(400);
      on({ type: "tool_call", call_id: `c-${seq}`, tool: "search_bank_docs", input: { query: message }, requires_confirmation: false });
      on({ type: "tool_result", call_id: `c-${seq++}`, tool: "search_bank_docs", ok: true, summary: "找到 3 段", result: {} });
      const text = message.includes("裁罰")
        ? "有：投信網路宣傳「買美債虧損的可能性是零」遭罰 60 萬 [KB-CASE-01-01]。"
        : message.includes("口語")
          ? "建議改成：「這檔基金不保證本金，可能會虧損。」（只是建議，要在卡片上按採納才生效）"
          : "「本金不受影響」會讓人以為不會虧損，屬保證本金的表示 [KB-REG-08-03]。";
      on({ type: "message", text, citations: [...text.matchAll(/KB-[A-Z]+-\d{2}-\d{2}/g)].map((m) => mockCitation(m[0])) });
      on({ type: "done", status: "completed" });
    },
    file: async () => null,
    passage: async (id) => mockCitation(id),
  };
}

function mockCitation(id: string): Citation {
  const p = PASSAGES[id];
  if (!p) return { id, valid: true, passage: { id, doc_id: id.replace(/-\d{2}$/, ""), title: id, category: "法規", version: "示範", effective_date: "2026-11-30", section: "—", text: "（示範模式：段落內容由後端提供）" } };
  return { id, valid: true, passage: { id, doc_id: id.replace(/-\d{2}$/, ""), title: p.title, category: id.includes("POL") ? "內規" : id.includes("CASE") ? "案例" : "法規", version: "示範", effective_date: "2026-11-30", section: p.section, text: p.text } };
}

/** 逐行比較（示範用；真後端用 difflib） */
function lineDiff(a: string, b: string): VersionDiff["pages"][number]["ops"] {
  const A = a.split("\n");
  const B = b.split("\n");
  const n = A.length;
  const m = B.length;
  const L = Array.from({ length: n + 1 }, () => new Array<number>(m + 1).fill(0));
  for (let i = n - 1; i >= 0; i--) for (let j = m - 1; j >= 0; j--) L[i][j] = A[i] === B[j] ? L[i + 1][j + 1] + 1 : Math.max(L[i + 1][j], L[i][j + 1]);
  const ops: VersionDiff["pages"][number]["ops"] = [];
  let i = 0;
  let j = 0;
  while (i < n || j < m) {
    if (i < n && j < m && A[i] === B[j]) { ops.push({ op: "equal", a: A[i], b: B[j] }); i++; j++; }
    else if (i < n && j < m && L[i + 1][j] === L[i][j + 1]) { ops.push({ op: "replace", a: A[i], b: B[j] }); i++; j++; }
    else if (j < m && (i >= n || L[i][j + 1] >= L[i + 1][j])) { ops.push({ op: "insert", a: "", b: B[j] }); j++; }
    else { ops.push({ op: "delete", a: A[i], b: "" }); i++; }
  }
  return ops;
}
