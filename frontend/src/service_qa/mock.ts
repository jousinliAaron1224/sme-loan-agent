// 流程 F 前端假資料（網址 ?demo=1 才啟用）：變更文件第 6 節的 6 通劇本，能走完 18.1 流程。
// 全部是虛構人物與假號碼（FAKE-ID-、FAKE-ACCT- 開頭，已遮罩）。分數照 18.2 權重算，只給前端示範用；正式結果以後端程式為準。
import type { OnQaEvent, ServiceQaApi } from "./serviceQaApi";
import type {
  Coaching,
  CoachingItem,
  QaBatchSummary,
  QaCallDetail,
  QaCallSummary,
  QaFinding,
  QaRisk,
  QaRiskDetail,
  QaRuleId,
  QaRuleResult,
  QaSegment,
  QaStep,
  SentimentLabel,
} from "./types";

const RULES: { rule_id: QaRuleId; label: string; weight: number }[] = [
  { rule_id: "R-QA01", label: "開場", weight: 10 },
  { rule_id: "R-QA02", label: "身分核對在先", weight: 30 },
  { rule_id: "R-QA03", label: "禁用語", weight: 20 },
  { rule_id: "R-QA04", label: "結尾", weight: 10 },
  { rule_id: "R-QA05", label: "不當推銷", weight: 20 },
  { rule_id: "R-QA06", label: "個資", weight: 10 },
];

const AGENTS: Record<string, string> = { "CS-01": "林佳穎", "CS-02": "陳冠宇", "CS-03": "張雅婷", "CS-04": "王志明" };

/** [秒, 講者, 文字, 客戶情緒（只標客戶）] */
type Line = [number, "客服" | "客戶", string, SentimentLabel?];

interface Script {
  call_id: string;
  agent_id: string;
  topic: string;
  started_at: string;
  duration: number;
  lines: Line[];
  /** 沒通過的規則：rule_id → [時間, 原句, 一句話說明] */
  fails: Partial<Record<QaRuleId, [number, string, string]>>;
  findings: Omit<QaFinding, "finding_id">[];
  risk: { level: QaRisk; reasons: string[]; keywords: string[]; unresolved: boolean };
  coaching: Omit<CoachingItem, "item_id">[];
}

const SCRIPTS: Script[] = [
  {
    call_id: "QA-01", agent_id: "CS-01", topic: "信用卡掛失", started_at: "2026-12-04 09:12", duration: 88,
    lines: [
      [0, "客服", "您好，示範銀行客服中心，我是工號 1021 林佳穎，很高興為您服務。"],
      [6, "客戶", "你好，我的信用卡好像掉了，要掛失。", "NEUTRAL"],
      [11, "客服", "了解，先幫您做身分核對，請問您的身分證字號和出生年月日？"],
      [18, "客戶", "身分證字號 FAKE-ID-****4321，生日是 70 年 5 月 3 日。", "NEUTRAL"],
      [26, "客服", "謝謝您，身分核對完成。請問是哪一張卡？最後一次使用是什麼時候？"],
      [33, "客戶", "白金卡，昨天晚上在超市刷過，之後就找不到了。", "NEUTRAL"],
      [40, "客服", "這張卡昨天晚上之後沒有新的交易，我現在立刻幫您辦理掛失止付。"],
      [50, "客戶", "好，那新卡多久會到？", "NEUTRAL"],
      [55, "客服", "掛失已經生效，新卡會在 7 個工作天內寄到您登記的地址，這次補發免手續費。"],
      [68, "客戶", "太好了，謝謝。", "POSITIVE"],
      [72, "客服", "請問今天的問題都處理好了嗎？還有其他需要幫忙的地方嗎？"],
      [78, "客戶", "沒有了，謝謝你。", "POSITIVE"],
      [82, "客服", "不客氣，感謝您的來電，祝您有美好的一天。"],
    ],
    fails: {},
    findings: [],
    risk: { level: "低", reasons: [], keywords: [], unresolved: false },
    coaching: [],
  },
  {
    call_id: "QA-02", agent_id: "CS-02", topic: "查詢扣款", started_at: "2026-12-04 09:40", duration: 84,
    lines: [
      [0, "客服", "您好，示範銀行客服，我是工號 1045 陳冠宇。"],
      [5, "客戶", "我要問一下，我這個月信用卡多扣了一筆錢。", "NEUTRAL"],
      [11, "客服", "我看一下，您最近一筆刷卡是 11 月 28 日網路商店 3,280 元，是這筆嗎？"],
      [21, "客戶", "對，就是這筆，我沒有買這個東西。", "NEUTRAL"],
      [27, "客服", "好的，那麻煩先跟您核對一下身分，請問您的身分證字號和生日？"],
      [34, "客戶", "欸你剛剛不是已經講出來了嗎？身分證 FAKE-ID-****8765。", "NEGATIVE"],
      [42, "客服", "謝謝，核對完成。這筆我幫您申請爭議款，會先暫停這筆扣款。"],
      [52, "客戶", "要多久才會有結果？你們上次也是拖很久。", "NEGATIVE"],
      [59, "客服", "一般大約 14 個工作天，處理進度會用簡訊通知您。"],
      [68, "客戶", "好吧。", "NEUTRAL"],
      [71, "客服", "請問今天的問題都處理好了嗎？還有其他需要幫忙的嗎？"],
      [76, "客戶", "沒有了。", "NEUTRAL"],
      [79, "客服", "感謝您的來電，再見。"],
    ],
    fails: {
      "R-QA02": [11, "您最近一筆刷卡是 11 月 28 日網路商店 3,280 元", "身分核對前就說出刷卡金額（重大缺失）"],
    },
    findings: [
      { category: "態度", rule_id: null, time: 34, quote: "欸你剛剛不是已經講出來了嗎？", message: "客戶察覺順序不對，客服沒有回應或致歉" },
    ],
    risk: { level: "中", reasons: ["客戶負面段落 2 段"], keywords: [], unresolved: false },
    coaching: [
      {
        rule_id: "R-QA02", problem: "身分核對前就說出帳務資訊", time: 11, quote: "您最近一筆刷卡是 11 月 28 日網路商店 3,280 元",
        suggestion: "先核對身分，再查詢與說明任何帳戶、交易、卡片資訊。",
        example: "了解您要查詢扣款，為了保護您的帳戶安全，先跟您核對身分，請問您的身分證字號和出生年月日？",
      },
    ],
  },
  {
    call_id: "QA-03", agent_id: "CS-03", topic: "定存解約", started_at: "2026-12-04 10:05", duration: 228,
    lines: [
      [0, "客服", "您好，示範銀行客服 1032 張雅婷為您服務。"],
      [8, "客戶", "我想問一下定存提前解約要怎麼辦。", "NEUTRAL"],
      [16, "客服", "好的，先跟您核對身分，請問身分證字號跟生日？"],
      [26, "客戶", "FAKE-ID-****1357，生日 65 年 2 月 10 日。", "NEUTRAL"],
      [40, "客服", "謝謝，核對完成。您有一筆 50 萬元的一年期定存，下個月到期。"],
      [58, "客戶", "對，我想提前解約，最近要用錢。", "NEUTRAL"],
      [75, "客服", "提前解約的話，利息會依實際存款期間打八折計算。"],
      [98, "客戶", "我是要繳房屋貸款的頭期款啦。", "NEUTRAL"],
      [112, "客服", "了解，恭喜您買房。"],
      [138, "客服", "不過其實我們有一檔示範高收益債基金，比定存好很多，您要不要考慮放一部分？"],
      [146, "客戶", "基金喔？會不會虧啊？", "MIXED"],
      [151, "客服", "這檔配息很穩，不太會虧，很多客戶都買。"],
      [165, "客戶", "我再想想好了，先幫我辦解約就好。", "NEGATIVE"],
      [180, "客服", "好的，定存解約請您帶身分證和印鑑到任一分行臨櫃辦理。"],
      [205, "客戶", "好。", "NEUTRAL"],
      [210, "客服", "請問今天的問題都處理好了嗎？還有其他需要的嗎？"],
      [218, "客戶", "沒有了。", "NEUTRAL"],
      [222, "客服", "感謝您來電，再見。"],
    ],
    fails: {
      "R-QA03": [151, "這檔配息很穩，不太會虧", "說了「不太會虧」，屬禁用語（隱含保證）"],
      "R-QA05": [138, "我們有一檔示範高收益債基金，比定存好很多", "客戶來辦解約，客服主動推銷基金且沒說明風險"],
    },
    findings: [
      { category: "不當推銷", rule_id: "R-QA05", time: 138, quote: "我們有一檔示範高收益債基金，比定存好很多", message: "客戶要用錢繳頭期款，仍推銷投資商品，未做適合度了解" },
      { category: "不當推銷", rule_id: "R-QA05", time: 151, quote: "這檔配息很穩，不太會虧", message: "客戶問風險時給了保證式回答，沒有說明可能虧損" },
    ],
    risk: { level: "中", reasons: ["客戶負面段落 1 段", "不當推銷可能引發客訴"], keywords: [], unresolved: false },
    coaching: [
      {
        rule_id: "R-QA03", problem: "使用禁用語「不太會虧」", time: 151, quote: "這檔配息很穩，不太會虧",
        suggestion: "不對投資商品做任何保證或暗示不會虧損；客戶問風險時，轉介理專說明。",
        example: "基金都有投資風險，可能會虧損，配息也不保證。如果您有興趣，我可以請分行理專另外跟您說明。",
      },
      {
        rule_id: "R-QA05", problem: "客戶來辦解約時主動推銷基金", time: 138, quote: "我們有一檔示範高收益債基金，比定存好很多",
        suggestion: "先把客戶要辦的事辦完；客服不主動推薦投資商品。",
        example: "定存解約的方式是……請問今天還有其他需要幫忙的嗎？",
      },
    ],
  },
  {
    call_id: "QA-04", agent_id: "CS-02", topic: "匯款延遲", started_at: "2026-12-04 10:48", duration: 112,
    lines: [
      [0, "客服", "您好，示範銀行客服，我是工號 1045 陳冠宇。"],
      [6, "客戶", "我昨天匯的錢到現在對方還沒收到，怎麼回事？", "NEGATIVE"],
      [14, "客服", "先跟您核對身分，請問身分證字號跟生日？"],
      [20, "客戶", "FAKE-ID-****2468，生日 60 年 8 月 8 日。", "NEUTRAL"],
      [28, "客服", "核對完成。您昨天下午 3 點 40 分有一筆跨行匯款 12 萬元，目前狀態是處理中。"],
      [42, "客戶", "處理中是什麼意思？我那邊廠商今天就要收到錢！", "NEGATIVE"],
      [52, "客服", "跨行匯款超過下午 3 點半，會在下一個營業日處理，可能要再等一下。"],
      [64, "客戶", "你們網銀上又沒寫，我等了一整天，這樣我要賠違約金耶。", "NEGATIVE"],
      [78, "客服", "這部分我會再幫您反映。"],
      [84, "客戶", "反映有什麼用？到底什麼時候會到？", "NEGATIVE"],
      [92, "客服", "這個我沒辦法確定，要看對方銀行。"],
      [100, "客戶", "我要去評議中心投訴你們。", "NEGATIVE"],
      [107, "客服", "好的，感謝您的來電。"],
    ],
    fails: {
      "R-QA04": [107, "好的，感謝您的來電。", "結尾沒確認問題是否解決"],
    },
    findings: [
      { category: "未解決", rule_id: null, time: 92, quote: "這個我沒辦法確定，要看對方銀行。", message: "沒給客戶明確的處理時間或下一步" },
      { category: "同理", rule_id: null, time: 78, quote: "這部分我會再幫您反映。", message: "客戶擔心違約金，客服沒有先回應客戶的損失" },
    ],
    risk: { level: "高", reasons: ["客戶負面段落 5 段", "出現「評議中心」「投訴」", "AI 判讀：問題未解決"], keywords: ["評議中心", "投訴"], unresolved: true },
    coaching: [
      {
        rule_id: null, problem: "沒有給明確的處理時間", time: 92, quote: "這個我沒辦法確定，要看對方銀行。",
        suggestion: "查得到的先講（入帳時間規則），查不到的承諾回電時間。",
        example: "這筆會在今天上午 10 點前送出，我先幫您追蹤，中午 12 點前回電告訴您對方銀行的入帳狀況。",
      },
      {
        rule_id: "R-QA04", problem: "結尾沒確認問題是否解決", time: 107, quote: "好的，感謝您的來電。",
        suggestion: "客戶情緒激動時更要收尾：重述處理方式與回電時間。",
        example: "我再跟您確認一次：中午 12 點前我回電給您入帳狀況。請問還有其他需要我幫忙的嗎？",
      },
    ],
  },
  {
    call_id: "QA-05", agent_id: "CS-04", topic: "網銀登入", started_at: "2026-12-04 11:20", duration: 78,
    lines: [
      [0, "客服", "示範銀行客服您好，我是工號 1077 王志明。"],
      [5, "客戶", "我網銀一直登入失敗，說密碼錯誤。", "NEGATIVE"],
      [11, "客服", "先幫您核對身分，請問身分證字號和生日？"],
      [17, "客戶", "FAKE-ID-****9753，生日 75 年 12 月 1 日。", "NEUTRAL"],
      [25, "客服", "謝謝。您的帳號是 FAKE-ACCT-******6789，對嗎？"],
      [33, "客戶", "對。", "NEUTRAL"],
      [36, "客服", "系統顯示密碼錯誤 3 次已經鎖定，我幫您解鎖，請用簡訊的一次性密碼重新設定。"],
      [50, "客戶", "好，我收到簡訊了……可以登入了。", "POSITIVE"],
      [62, "客服", "太好了。請問問題都解決了嗎？還有其他需要幫忙的嗎？"],
      [68, "客戶", "沒有了，謝謝。", "POSITIVE"],
      [72, "客服", "感謝您的來電。"],
    ],
    fails: {
      "R-QA06": [25, "您的帳號是 FAKE-ACCT-******6789", "客服唸出完整帳號（已遮罩顯示）"],
    },
    findings: [],
    risk: { level: "低", reasons: [], keywords: [], unresolved: false },
    coaching: [
      {
        rule_id: "R-QA06", problem: "唸出完整帳號", time: 25, quote: "您的帳號是 FAKE-ACCT-******6789",
        suggestion: "只唸末四碼，或請客戶說出末四碼來確認。",
        example: "請問您要登入的是末四碼 6789 的帳戶嗎？",
      },
    ],
  },
  {
    call_id: "QA-06", agent_id: "CS-01", topic: "一般詢問", started_at: "2026-12-04 11:52", duration: 40,
    lines: [
      [0, "客服", "您好，示範銀行。"],
      [3, "客戶", "請問你們分行星期六有開嗎？", "NEUTRAL"],
      [9, "客服", "部分分行週六有營業，請問您在哪一區？"],
      [14, "客戶", "台北市大安區。", "NEUTRAL"],
      [19, "客服", "大安區有一家示範分行週六上午 9 點到 12 點有營業，可以辦理存提款跟開戶。"],
      [33, "客戶", "好，那我週六過去。", "NEUTRAL"],
      [37, "客服", "好的，再見。"],
    ],
    fails: {
      "R-QA01": [0, "您好，示範銀行。", "開場沒說姓名或工號"],
      "R-QA04": [37, "好的，再見。", "結尾沒確認問題已解決、沒問其他需要"],
    },
    findings: [],
    risk: { level: "低", reasons: [], keywords: [], unresolved: false },
    coaching: [
      {
        rule_id: "R-QA01", problem: "開場沒說姓名或工號", time: 0, quote: "您好，示範銀行。",
        suggestion: "開場說出銀行名稱與自己的名字或工號。",
        example: "您好，示範銀行客服中心，我是工號 1021 林佳穎，很高興為您服務。",
      },
      {
        rule_id: "R-QA04", problem: "結尾沒確認", time: 37, quote: "好的，再見。",
        suggestion: "掛電話前確認問題已解決，並詢問還有沒有其他需要。",
        example: "請問這樣有回答到您的問題嗎？還有其他需要幫忙的地方嗎？",
      },
    ],
  },
];

// ---- 狀態（模組層；重新整理就回到初始） ----

interface MockCall {
  script: Script;
  status: "pending" | "scored";
  coaching: Coaching;
  escalation: QaCallSummary["escalation"];
}

const SESSION = "demo-service-qa";
const store: Record<string, MockCall> = Object.fromEntries(
  SCRIPTS.map((s) => [s.call_id, { script: s, status: "pending", coaching: emptyCoaching(), escalation: null } as MockCall]),
);
let ranAt: string | null = null;
let caseSeq = 100;
const pendingActions: Record<string, { callId: string }> = {};
let actionSeq = 1;

function emptyCoaching(): Coaching {
  return { status: "none", items: [], note: "", edited_by_human: false, sent_at: null, sent_by: "" };
}

const sleep = (ms: number) => new Promise((r) => window.setTimeout(r, ms));
const clone = <T,>(v: T): T => JSON.parse(JSON.stringify(v)) as T;
const now = () => new Date().toLocaleString("zh-TW", { hour12: false });

function rulesOf(s: Script): QaRuleResult[] {
  return RULES.map((r) => {
    const f = s.fails[r.rule_id];
    return {
      ...r,
      score: f ? 0 : r.weight,
      passed: !f,
      major: !!f && r.rule_id === "R-QA02",
      time: f ? f[0] : null,
      quote: f ? f[1] : "",
      message: f ? f[2] : "",
      checked_by: r.rule_id === "R-QA05" ? "program+ai" : "program",
    };
  });
}

function scoreOf(s: Script): number {
  return rulesOf(s).reduce((a, r) => a + r.score, 0);
}

function segmentsOf(s: Script): QaSegment[] {
  return s.lines.map(([start, role, text], i) => ({
    seg_id: i,
    speaker: role === "客服" ? "spk_0" : "spk_1",
    role,
    start,
    end: s.lines[i + 1]?.[0] ?? s.duration,
    text,
  }));
}

function summaryOf(c: MockCall): QaCallSummary {
  const s = c.script;
  const scored = c.status === "scored";
  return {
    call_id: s.call_id,
    agent_id: s.agent_id,
    agent_name: AGENTS[s.agent_id],
    topic: s.topic,
    started_at: s.started_at,
    duration: s.duration,
    status: c.status,
    score: scored ? scoreOf(s) : null,
    risk: scored ? s.risk.level : null,
    failed_rules: scored ? (Object.keys(s.fails) as QaRuleId[]) : [],
    needs_callback: scored && s.risk.level === "高",
    has_misselling: scored && !!s.fails["R-QA05"],
    coaching_status: c.coaching.status,
    escalation: c.escalation,
  };
}

function batchSummary(): QaBatchSummary {
  const done = Object.values(store).filter((c) => c.status === "scored");
  const scores = done.map((c) => scoreOf(c.script));
  const fails = (id: QaRuleId) => done.filter((c) => c.script.fails[id]).length;
  return {
    scored: done.length,
    total: SCRIPTS.length,
    avg_score: scores.length ? Math.round(scores.reduce((a, b) => a + b, 0) / scores.length) : null,
    pass_rates: RULES.map((r) => ({ rule_id: r.rule_id, label: r.label, passed: done.length - fails(r.rule_id), total: done.length })),
    top_issues: RULES.map((r) => ({ rule_id: r.rule_id, label: r.label, count: fails(r.rule_id) }))
      .filter((x) => x.count > 0)
      .sort((a, b) => b.count - a.count)
      .slice(0, 3),
    callbacks: done
      .filter((c) => c.script.risk.level === "高")
      .map((c) => ({ call_id: c.script.call_id, agent_name: AGENTS[c.script.agent_id], topic: c.script.topic, reasons: c.script.risk.reasons })),
    ran_at: ranAt,
  };
}

function detailOf(c: MockCall): QaCallDetail {
  const s = c.script;
  const scored = c.status === "scored";
  const segs = segmentsOf(s);
  const risk: QaRiskDetail = {
    ...s.risk,
    negative_count: s.lines.filter((l) => l[3] === "NEGATIVE").length,
  };
  return clone({
    ...summaryOf(c),
    segments: segs,
    sentiment: scored
      ? {
          service: "Amazon Comprehend",
          mode: "mock" as const,
          points: s.lines
            .map((l, i) => ({ l, i }))
            .filter(({ l }) => l[1] === "客戶")
            .map(({ l, i }) => ({
              seg_id: i,
              start: l[0],
              label: l[3] ?? "NEUTRAL",
              negative: l[3] === "NEGATIVE" ? 0.82 : l[3] === "MIXED" ? 0.45 : l[3] === "POSITIVE" ? 0.03 : 0.12,
            })),
        }
      : null,
    rules: scored ? rulesOf(s) : [],
    findings: scored ? s.findings.map((f, i) => ({ ...f, finding_id: `QF-${s.call_id.slice(3)}-${String(i + 1).padStart(2, "0")}` })) : [],
    unverified: [],
    risk_detail: scored ? risk : null,
    coaching: c.coaching,
    session_id: SESSION,
  });
}

function need(callId: string): MockCall {
  const c = store[callId];
  if (!c) throw new Error(`找不到通話 ${callId}`);
  return c;
}

const STEPS: { step: QaStep; label: string }[] = [
  { step: "transcript", label: "讀逐字稿" },
  { step: "scorecard", label: "程式檢核 R-QA01～06" },
  { step: "sentiment", label: "情緒曲線" },
  { step: "findings", label: "AI 判讀（驗證原句）" },
  { step: "score", label: "算分數與客訴風險" },
  { step: "coaching", label: "寫輔導卡" },
];

/** 「問 AI」的固定回答（示範用） */
function cannedAnswer(message: string): string {
  if (/不當推銷|推銷|R-QA05/.test(message))
    return "QA-03 客戶打來是要辦定存解約、準備繳房貸頭期款，客服在 02:18 主動推薦高收益債基金，02:31 又說「配息很穩，不太會虧」，沒有說明投資風險，符合 R-QA05（不當推銷）與 R-QA03（禁用語）。建議按「轉法遵」交給法遵檢核。";
  if (/回電|風險|投訴/.test(message))
    return "QA-04 客戶有 5 段明顯負面發言，01:40 說「我要去評議中心投訴」，而且客服沒給明確的處理時間，程式判定客訴風險「高」，已列入需回電清單。系統不會自動聯絡客戶，請主管安排回電。";
  if (/身分|R-QA02|核對/.test(message))
    return "QA-02 客服在 00:11 先說出最近一筆刷卡金額，00:27 才核對身分。R-QA02 要求談到帳戶、交易、卡片資訊之前先完成身分核對，所以算重大缺失（扣 30 分）。";
  return "分數由程式依評分表計算，我只能提出附原句與時間點的發現。你可以問：「這通為什麼算不當推銷？」「QA-04 為什麼要回電？」";
}

export const mockApi: ServiceQaApi = {
  async calls() {
    await sleep(80);
    return clone({ calls: Object.values(store).map(summaryOf), summary: batchSummary(), session_id: SESSION });
  },
  async call(callId) {
    await sleep(60);
    return detailOf(need(callId));
  },
  async runBatch(onEvent: OnQaEvent) {
    onEvent({ type: "turn_start", provider: "mock", model: "mock-service-qa" });
    const all = Object.values(store);
    for (let i = 0; i < all.length; i++) {
      const c = all[i];
      for (const st of STEPS) {
        onEvent({ type: "qa_progress", index: i + 1, total: all.length, call_id: c.script.call_id, step: st.step, label: st.label, done: false });
        await sleep(110);
        onEvent({ type: "qa_progress", index: i + 1, total: all.length, call_id: c.script.call_id, step: st.step, label: st.label, done: true });
      }
      c.status = "scored";
      if (c.coaching.status === "none" && c.script.coaching.length)
        c.coaching = {
          ...emptyCoaching(),
          status: "draft",
          items: c.script.coaching.map((it, k) => ({ ...it, item_id: `CI-${c.script.call_id.slice(3)}-${k + 1}` })),
        };
      ranAt = now();
      onEvent({ type: "call_scored", call: summaryOf(c), summary: batchSummary() });
    }
    onEvent({ type: "message", text: `批次品檢完成：${all.length} 通，平均 ${batchSummary().avg_score} 分。`, citations: [] });
    onEvent({ type: "done", status: "completed" });
  },
  async patchCoaching(callId, body) {
    await sleep(60);
    const c = need(callId);
    if (c.coaching.status === "sent") throw new Error("輔導卡已送出，不能再改");
    c.coaching = { ...c.coaching, items: clone(body.items), note: body.note ?? c.coaching.note, edited_by_human: true, status: "draft" };
    return detailOf(c);
  },
  async sendCoaching(callId, onEvent) {
    const c = need(callId);
    await sleep(120);
    const action_id = `act-${actionSeq++}`;
    pendingActions[action_id] = { callId };
    onEvent({ type: "tool_call", call_id: action_id, tool: "send_coaching", input: { call_id: callId }, requires_confirmation: true });
    onEvent({
      type: "confirmation_required",
      action_id,
      call_id: action_id,
      tool: "send_coaching",
      input: { call_id: callId },
      card: {
        title: "送出輔導卡",
        fields: [
          { label: "通話", value: `${callId} ${c.script.topic}` },
          { label: "客服人員", value: `${c.script.agent_id} ${AGENTS[c.script.agent_id]}` },
          { label: "輔導項目", value: `${c.coaching.items.length} 項` },
          { label: "送到", value: "客服人員的輔導清單（系統內）" },
        ],
        notice: "只做輔導，不做懲處；系統不會聯絡客戶。送出後記入稽核紀錄。",
      },
    });
    onEvent({ type: "done", status: "awaiting_confirmation" });
  },
  async decide(actionId, _sessionId, approve, onEvent) {
    const p = pendingActions[actionId];
    delete pendingActions[actionId];
    await sleep(120);
    if (!p) {
      onEvent({ type: "error", message: "這張確認卡已失效" });
      onEvent({ type: "done", status: "error" });
      return;
    }
    if (!approve) {
      onEvent({ type: "message", text: "已取消，輔導卡維持草稿。", citations: [] });
      onEvent({ type: "done", status: "completed" });
      return;
    }
    const c = need(p.callId);
    c.coaching = { ...c.coaching, status: "sent", sent_at: now(), sent_by: "何主管（示範）" };
    onEvent({ type: "tool_result", call_id: actionId, tool: "send_coaching", ok: true, summary: "輔導卡已送出", result: c.coaching, decision: "approved" });
    onEvent({ type: "coaching_sent", call_id: p.callId, coaching: clone(c.coaching) });
    onEvent({ type: "done", status: "completed" });
  },
  async escalate(callId) {
    await sleep(150);
    const c = need(callId);
    if (!c.script.fails["R-QA05"]) throw new Error("這通沒有不當推銷，不用轉法遵");
    if (!c.escalation) c.escalation = { case_id: `CP-${++caseSeq}`, escalated_at: now(), by: "何主管（示範）" };
    return { case_id: c.escalation.case_id, call: detailOf(c) };
  },
  async chat(_sessionId, message, onEvent) {
    await sleep(400);
    onEvent({ type: "message", text: cannedAnswer(message), citations: [] });
    onEvent({ type: "done", status: "completed" });
  },
};
