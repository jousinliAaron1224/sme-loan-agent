// AI 小幫手前端 mock（只在網址有 ?demo=1 時用；後端 mock_guide.py 好了之後就不需要）。
// 能走完變更文件第 9 節劇本 1（小吃店→貸款申請＋文件準備）、2（存錢→理財健檢）、4（ATM 詐騙→緊急卡），
// 另外粗略涵蓋劇本 3（進度追蹤）、5（股票紅線）、6（FAQ＋遮罩提醒）。目錄內容照第 7.1 節。
import type { ChatRequest, EmergencySection, FeatureCard, FeatureEntry, GuideEvent, HandoffRequest, HandoffResponse } from "./types";

const CATALOG: FeatureEntry[] = [
  { id: "personal.loan", name: "個人信貸", segment: "personal", summary: "試算還款壓力、比較貸款方案、準備申請", route: "#/personal/loan", status: "available" },
  { id: "personal.planning", name: "理財健檢", segment: "personal", summary: "預估月底結餘與存款目標達標時間", route: "#/personal/checkup", status: "available" },
  { id: "personal.account", name: "帳戶與支出", segment: "personal", summary: "查餘額、看每日花費與固定扣款", route: "#/personal/accounts", status: "available" },
  { id: "business.loan_apply", name: "貸款申請", segment: "business", summary: "週轉金、設備等融資，線上先填基本資料", route: "#/business", status: "available" },
  { id: "business.documents", name: "文件準備", segment: "business", summary: "申請前要準備哪些文件，AI 逐項檢查", route: "#/business", status: "available" },
  { id: "business.precheck", name: "初步徵信評估", segment: "business", summary: "送件前先看哪裡可能被退件", route: "#/business", status: "available" },
  { id: "business.tracking", name: "進度追蹤", segment: "business", summary: "查詢已送出申請的進度", route: "#/business", status: "available" },
];

const EMERGENCY: { id: string; words: string[]; section: EmergencySection }[] = [
  { id: "EM-01", words: ["卡片不見", "卡掉了", "遺失", "被偷"], section: { rule_id: "EM-01", title: "卡片遺失", lines: ["請立刻打 24 小時客服專線停卡", "示範客服專線 0800-000-000（虛構）"] } },
  { id: "EM-02", words: ["盜刷", "不是我刷的", "莫名扣款"], section: { rule_id: "EM-02", title: "被盜刷", lines: ["請立刻打 24 小時客服專線停卡，再留言給行員協助後續處理", "示範客服專線 0800-000-000（虛構）"] } },
  { id: "EM-03", words: ["詐騙", "被騙", "解除分期", "分期設定", "ATM", "假客服", "投資群組"], section: { rule_id: "EM-03", title: "懷疑被詐騙", lines: ["撥打 165 反詐騙諮詢專線", "有人要您去 ATM 或網銀「解除設定」「退款」：這是詐騙，請不要操作，掛掉電話"] } },
  { id: "EM-04", words: ["帳號被盜", "帳戶被盜", "登入我的網銀"], section: { rule_id: "EM-04", title: "帳戶被盜", lines: ["請打客服專線暫停網銀，並盡快更改密碼", "示範客服專線 0800-000-000（虛構）"] } },
];

const SENSITIVE = [/[A-Z][12]\d{8}/i, /\d{4}[- ]?\d{4}[- ]?\d{4}[- ]?\d{4}/, /密碼/, /\d{10,14}/];

type Stage = "start" | "ask_amount" | "ask_saving" | "ask_need";
interface Conv {
  stage: Stage;
  segment?: "personal" | "business";
  topic?: string;
  asked: number;
  turn: number;
}
const convs = new Map<string, Conv>();
let seq = 0;

const sleep = (ms: number, signal?: AbortSignal) =>
  new Promise<void>((res, rej) => {
    const t = setTimeout(res, ms);
    signal?.addEventListener("abort", () => {
      clearTimeout(t);
      rej(new DOMException("aborted", "AbortError"));
    });
  });

const has = (s: string, words: string[]) => words.some((w) => s.toLowerCase().includes(w.toLowerCase()));
const card = (id: string, reason: string): FeatureCard => ({ ...CATALOG.find((f) => f.id === id)!, reason });

export async function catalog(): Promise<FeatureEntry[]> {
  await sleep(80);
  return CATALOG;
}

export async function reset(conversation_id: string): Promise<void> {
  convs.delete(conversation_id);
}

export async function handoff(body: HandoffRequest): Promise<HandoffResponse> {
  await sleep(400);
  if (!body.confirmed) throw new Error("請先確認留言內容");
  const d = new Date();
  const ymd = `${d.getFullYear()}${String(d.getMonth() + 1).padStart(2, "0")}${String(d.getDate()).padStart(2, "0")}`;
  seq += 1;
  return { id: `GL-${ymd}-${String(seq + 2).padStart(3, "0")}` };
}

/** 依目前對話狀態決定這一輪要送的事件 */
function plan(c: Conv, msg: string): GuideEvent[] {
  const out: GuideEvent[] = [];
  const say = (text: string) => out.push({ type: "text_delta", text });

  // F-269：敏感資料提醒（劇本 6 第二句）
  if (SENSITIVE.some((r) => r.test(msg))) {
    say("為了您的安全，請不要在這裡輸入身分證字號、帳號或密碼。您剛剛的內容我已經遮起來了。\n還有什麼我可以幫您？");
    return out;
  }

  // F-267：緊急規則（程式先查，不經模型）
  const hits = EMERGENCY.filter((r) => has(msg, r.words));
  if (hits.length) {
    out.push({ type: "emergency_card", title: "先處理緊急狀況", sections: hits.map((h) => h.section) });
    if (hits.some((h) => h.id === "EM-03")) {
      say("這是常見的詐騙手法：銀行和政府機關不會打電話要您去 ATM 或網銀操作「解除分期」「退款」。請先掛掉電話、不要匯款；有疑慮就撥 165，或留言給行員，我們會聯絡您。");
    } else {
      say("請先照上面的方式處理。處理好之後，如果還需要協助，可以留言給行員。");
    }
    c.stage = "start";
    return out;
  }

  // 等回答：金額（劇本 1）
  if (c.stage === "ask_amount") {
    c.stage = "start";
    const amount = msg.replace(/[。！!]/g, "").slice(0, 12);
    say("這兩個服務適合您：");
    out.push({
      type: "feature_cards",
      cards: [card("business.loan_apply", "換設備的錢可以申請週轉或設備貸款，線上先填基本資料"), card("business.documents", "申請前先看要準備哪些文件，AI 幫您逐項檢查")],
      summary: `${c.topic ?? "商家需要資金"}，${amount.includes("不確定") ? "金額還不確定" : `資金需求約 ${amount}`}`.slice(0, 80),
    });
    say("還有其他想問的嗎？");
    return out;
  }

  // 等回答：每月能存多少（劇本 2）
  if (c.stage === "ask_saving") {
    c.stage = "start";
    const amount = msg.replace(/[。！!]/g, "").slice(0, 12);
    const summary = `想開始存錢理財，每月大約可存 ${amount}，想請理專協助規劃`;
    say("可到理財健檢試算月底結餘及存款目標。");
    out.push({ type: "feature_cards", cards: [card("personal.planning", "算出每月結餘，以及多久能達到存款目標")], summary });
    out.push({ type: "handoff_form", summary });
    return out;
  }

  // 劇本 5：紅線（不點名商品）
  if (has(msg, ["股票", "基金", "買哪", "哪支", "報明牌"])) {
    say("我不能推薦特定的股票或基金。您可用理財健檢整理收支，並留言請理專說明投資問題。");
    out.push({ type: "feature_cards", cards: [card("personal.planning", "先整理每月收支與存款目標")], summary: "想了解投資方向，請理專協助" });
    return out;
  }

  if (has(msg, ["個人信貸", "個人貸款", "居家翻修", "信貸"]) && !has(msg, ["公司", "企業", "商家"])) {
    say("可先做個人信貸試算。");
    out.push({ type: "feature_cards", cards: [card("personal.loan", "先比較還款月付與月底結餘")], summary: msg.slice(0, 80) });
    return out;
  }

  // 劇本 3：進度
  if (has(msg, ["進度", "到哪", "審核到"])) {
    say("可以用「進度追蹤」查已送出的申請：");
    out.push({ type: "feature_cards", cards: [card("business.tracking", "直接看您送出的申請現在走到哪一步")], summary: "想查詢已送出的貸款申請進度" });
    return out;
  }

  // 劇本 6：FAQ
  if (has(msg, ["開戶", "要帶什麼"])) {
    say("開戶一般要帶雙證件（身分證和第二證件）、印章，以及開戶用的初始存款；公司開戶另外要準備登記文件。實際規定以銀行公告為準。\n出處：常見問題〈開戶要帶什麼〉");
    return out;
  }

  // 劇本 1 開頭／公司需要資金
  if (has(msg, ["小吃店", "冰箱", "爐具", "設備", "公司需要資金", "公司", "商家", "資金", "週轉"])) {
    c.segment = "business";
    if (has(msg, ["小吃店", "冰箱", "爐具"])) c.topic = "開小吃店，想換冰箱與爐具，現金不太夠";
    else c.topic = c.topic ?? "公司需要資金";
    if (has(msg, ["文件"])) {
      say("申請前可以先用「文件準備」看要準備哪些文件：");
      out.push({ type: "feature_cards", cards: [card("business.documents", "逐項列出要準備的文件，AI 幫您檢查缺什麼")], summary: "要準備企業貸款申請文件" });
      return out;
    }
    if (msg.trim() === "公司／商家") {
      c.stage = "ask_need";
      c.asked += 1;
      say("好的！您的公司想處理什麼？");
      out.push({ type: "choices", options: ["需要資金", "準備貸款文件", "查申請進度", "其他"] });
      return out;
    }
    c.stage = "ask_amount";
    c.asked += 1;
    say("了解！想確認一下：大概需要多少錢？");
    out.push({ type: "choices", options: ["50 萬以下", "50～300 萬", "300 萬以上", "還不確定"] });
    return out;
  }

  if (has(msg, ["貸款文件", "準備文件", "文件"])) {
    say("申請前可以先用「文件準備」看要準備哪些文件：");
    out.push({ type: "feature_cards", cards: [card("business.documents", "逐項列出要準備的文件，AI 幫您檢查缺什麼")], summary: "要準備企業貸款申請文件" });
    return out;
  }

  // 劇本 2 開頭
  if (has(msg, ["存錢", "理財"])) {
    c.segment = "personal";
    c.stage = "ask_saving";
    c.asked += 1;
    say("好的！想先了解一下：現在每月大概能存多少？");
    out.push({ type: "choices", options: ["5 千以下", "5 千～2 萬", "2 萬以上", "還不確定"] });
    return out;
  }

  if (has(msg, ["退休", "轉帳", "匯款"])) {
    say("您可留下需要協助的項目，請行員聯絡您。");
    out.push({ type: "handoff_form", summary: msg.slice(0, 80) });
    return out;
  }

  if (has(msg, ["帳戶", "餘額", "支出", "花費", "訂閱"])) {
    say("可從帳戶與支出查看示範帳本。");
    out.push({ type: "feature_cards", cards: [card("personal.account", "查看餘額、每日花費與固定扣款")], summary: msg.slice(0, 80) });
    return out;
  }

  if (msg.trim() === "個人") {
    c.segment = "personal";
    c.stage = "ask_need";
    c.asked += 1;
    say("好的！您想處理什麼？");
    out.push({ type: "choices", options: ["試算個人信貸", "開始存錢／理財", "看帳戶與支出", "其他"] });
    return out;
  }

  if (msg.trim() === "我也不確定") {
    say("沒關係！用一句話說說您遇到的狀況就好，例如「我想開始存錢」或「店裡要週轉」。");
    return out;
  }

  // 問太多或聽不懂 → 留言（F-263 最多 3 題）
  const summary = msg.slice(0, 80);
  say("這個我不太確定該帶您去哪裡。可以留言給行員，我會把您的需求整理好轉給他。");
  out.push({ type: "handoff_form", summary });
  return out;
}

export async function chat(body: ChatRequest, onEvent: (e: GuideEvent) => void, signal?: AbortSignal): Promise<void> {
  const c = convs.get(body.conversation_id) ?? { stage: "start" as Stage, asked: 0, turn: 0 };
  convs.set(body.conversation_id, c);
  c.turn += 1;
  if (c.turn > 20) throw new Error("這段對話已經很長了，請按「重新開始」或留言給行員");
  if (body.message.length > 500) throw new Error("訊息太長了，請精簡在 500 字以內");
  if (c.asked >= 3 && (c.stage === "ask_need" || c.stage === "start")) c.stage = "start";

  await sleep(350, signal);
  for (const e of plan(c, body.message)) {
    if (e.type === "text_delta") {
      // 一次吐 2 個字，模擬串流
      for (let i = 0; i < e.text.length; i += 2) {
        onEvent({ type: "text_delta", text: e.text.slice(i, i + 2) });
        await sleep(22, signal);
      }
      onEvent({ type: "text_delta", text: "\n" });
    } else {
      onEvent(e);
      await sleep(120, signal);
    }
  }
  onEvent({ type: "done", turn: c.turn, remaining_turns: 20 - c.turn });
}
