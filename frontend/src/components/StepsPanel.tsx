import { useEffect, useRef } from "react";
import { displayText } from "../lib/displayText";
import type { AgentEvent } from "../types";

// 右側「步驟」（原 F-05 Agent 步驟面板；F-280 起只顯示中文名稱與結果句；F-362 標題由「AI 做了什麼」改「步驟」、結果句套顯示過濾）

export const TOOL_LABELS: Record<string, string> = {
  get_account_balance: "查帳戶餘額",
  get_recent_transactions: "查近期交易",
  calculate_spending_stats: "計算支出統計",
  list_payees: "查約定收款人",
  transfer_funds: "轉帳",
  search_bank_docs: "搜尋銀行文件",
  get_client_profile: "讀客戶概況",
  get_holdings: "讀持有部位",
  analyze_portfolio: "現況健檢",
  plan_goal: "目標試算",
  search_products: "篩選商品",
  build_allocation: "建立配置方案",
  run_stress_test: "壓力測試",
  write_section: "寫建議書段落",
  check_compliance: "合規檢查",
  submit_for_review: "送出主管覆核",
  get_proposal: "讀目前建議書",
  transcribe_meeting: "錄音轉逐字稿",
  summarize_meeting: "整理面談重點",
  extract_document: "判讀他行文件",
  get_credit_case: "讀授信案件",
  get_borrower_profile: "讀借戶概況",
  check_documents: "文件齊備檢查",
  get_external_checks: "查聯徵與外部資料",
  analyze_financials: "財務分析",
  analyze_bank_relationship: "往來實績",
  cross_validate: "三流交叉驗證",
  estimate_credit_need: "額度試算",
  evaluate_collateral: "擔保與信保",
  score_credit: "5P 與內部評等",
  propose_terms: "授信條件建議",
  check_credit_compliance: "授信合規檢查",
  request_ai_review: "AI 審查員審查",
  answer_review_question: "回覆審查員",
  submit_credit_case: "送審查部",
  update_credit_case: "記下 RM 改的條件",
};

export interface Demo {
  llm: string;      // bedrock／anthropic／mock
  cloud: string;    // aws／mock
}

export interface Turn {
  id: number;
  question: string;
  events: AgentEvent[];
}

// F-280（鐵律 34）：模組頁不顯示工具英文名、參數 JSON、模型名稱、思考文字；只列中文名稱＋結果句。
function Step({ event, results }: { event: AgentEvent; results: Map<string, Extract<AgentEvent, { type: "tool_result" }>> }) {
  switch (event.type) {
    case "tool_call": {
      const result = results.get(event.call_id);
      return (
        <div className={`step step-tool ${result ? (result.ok ? "ok" : "fail") : "running"}`}>
          <strong>{TOOL_LABELS[event.tool] ?? "處理中"}</strong>
          {event.requires_confirmation && <span className="badge badge-warn">需確認</span>}
          <div className="step-result">
            {result ? displayText(result.summary) : event.requires_confirmation ? "等待確認" : "執行中"}
          </div>
        </div>
      );
    }
    case "confirmation_required":
      return (
        <div className="step step-confirm">
          <span className="badge badge-warn">等待確認</span>
          <p>{displayText(event.card.title)}</p>
        </div>
      );
    case "error":
      return (
        <div className="step step-error">
          <span className="badge badge-err">錯誤</span>
          <p>{event.message}</p>
        </div>
      );
    default:
      return null;
  }
}

/** demo 參數保留給既有呼叫端，畫面不再顯示服務與模型（F-280） */
export function StepsPanel({ turns }: { turns: Turn[]; demo?: Demo }) {
  const bottom = useRef<HTMLDivElement>(null);
  useEffect(() => {
    bottom.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [turns]);
  return (
    <aside className="steps">
      <h2>步驟</h2>
      {turns.length === 0 && <p className="muted">尚無紀錄</p>}
      {turns.map((turn) => {
        const results = new Map<string, Extract<AgentEvent, { type: "tool_result" }>>();
        turn.events.forEach((e) => e.type === "tool_result" && results.set(e.call_id, e));
        return (
          <section key={turn.id} className="turn">
            <div className="turn-q">「{displayText(turn.question)}」</div>
            {turn.events.map((e, i) => (
              <Step key={i} event={e} results={results} />
            ))}
          </section>
        );
      })}
      <div ref={bottom} />
    </aside>
  );
}
