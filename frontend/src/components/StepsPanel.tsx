import { useEffect, useRef } from "react";
import type { AgentEvent } from "../types";

// 右側「Agent 步驟面板」（F-05）：把每一輪的事件逐步畫出來，讓評審看出 Agent 在辦事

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
  get_external_checks: "查聯徵與外部資料（模擬）",
  analyze_financials: "財務分析",
  analyze_bank_relationship: "往來實績",
  cross_validate: "三流交叉驗證",
  estimate_credit_need: "額度試算",
  evaluate_collateral: "擔保與信保",
  score_credit: "5P 與內部評等",
  propose_terms: "授信條件建議",
  check_credit_compliance: "授信合規檢查",
  request_ai_review: "AI 審查員審查",
  answer_review_question: "回覆審查員（只有 RM 能回覆）",
  submit_credit_case: "送審查部",
  update_credit_case: "記下 RM 改的條件",
};

// F-35 服務標籤：每個工具用到哪些服務（模型類的看 LLM provider，AWS 類的看 cloud 模式）
const TOOL_SERVICES: Record<string, string[]> = {
  search_bank_docs: ["資料檢索"],
  check_compliance: ["規則檢查", "Guardrails"],
  write_section: ["規則檢查"],
  transcribe_meeting: ["Transcribe", "Guardrails"],
  summarize_meeting: ["Bedrock · Claude", "Comprehend"],
  extract_document: ["Bedrock · 看圖", "Guardrails"],
  check_credit_compliance: ["規則檢查", "Guardrails"],
  request_ai_review: ["Bedrock · Claude"],
};
const AWS_SERVICES = new Set(["Transcribe", "Guardrails", "Comprehend", "S3"]);
const MODEL_SERVICES = new Set(["Bedrock · Claude", "Bedrock · 看圖"]);

export interface Demo {
  llm: string;      // bedrock／anthropic／mock
  cloud: string;    // aws／mock
}

function ServiceTags({ tool, demo, result }: { tool: string; demo: Demo; result?: Record<string, unknown> | null }) {
  const services = TOOL_SERVICES[tool];
  if (!services) return null;
  return (
    <span className="svc-tags">
      {services.map((s) => {
        let label = s;
        let isDemo = false;
        if (MODEL_SERVICES.has(s)) {
          if (demo.llm === "anthropic") label = s === "Bedrock · 看圖" ? "Claude 看圖" : "Claude（Anthropic API）";
          isDemo = demo.llm === "mock";
        } else if (AWS_SERVICES.has(s)) {
          const mode = (result?.mode as string | undefined) ?? demo.cloud;
          isDemo = mode !== "aws";
        }
        const fallback = typeof result?.fallback === "string";
        return (
          <span key={s} className={`svc-tag${fallback && AWS_SERVICES.has(s) ? " svc-fallback" : ""}`}>
            {label}
            {isDemo ? "・示範" : ""}
          </span>
        );
      })}
    </span>
  );
}

export interface Turn {
  id: number;
  question: string;
  events: AgentEvent[];
}

function Step({ event, results, demo }: { event: AgentEvent; results: Map<string, Extract<AgentEvent, { type: "tool_result" }>>; demo: Demo }) {
  switch (event.type) {
    case "turn_start":
      return <div className="step step-meta">模型：{event.provider} / {event.model}</div>;
    case "thought":
      return (
        <div className="step step-thought">
          <span className="badge">想做什麼</span>
          <p>{event.text}</p>
        </div>
      );
    case "tool_call": {
      const result = results.get(event.call_id);
      return (
        <div className={`step step-tool ${result ? (result.ok ? "ok" : "fail") : "running"}`}>
          <span className="badge">呼叫工具</span>
          <strong>{TOOL_LABELS[event.tool] ?? event.tool}</strong> <code>{event.tool}</code>
          <ServiceTags tool={event.tool} demo={demo} result={(result?.result as Record<string, unknown> | undefined) ?? null} />
          {event.requires_confirmation && <span className="badge badge-warn">需確認</span>}
          {event.tool === "search_bank_docs" ? (
            <div className="step-query">查詢：「{String(event.input.query ?? "")}」</div>
          ) : (
            <pre>{JSON.stringify(event.input, null, 1)}</pre>
          )}
          <div className="step-result">
            {result ? `→ ${result.summary}` : event.requires_confirmation ? "→ 等待使用者確認…" : "→ 執行中…"}
          </div>
        </div>
      );
    }
    case "confirmation_required":
      return (
        <div className="step step-confirm">
          <span className="badge badge-warn">等待確認</span>
          <p>{event.card.title}：已暫停，使用者按「確認」才會執行</p>
        </div>
      );
    case "message":
      return (
        <div className="step step-message">
          <span className="badge">回覆使用者</span>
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

export function StepsPanel({ turns, demo = { llm: "mock", cloud: "mock" } }: { turns: Turn[]; demo?: Demo }) {
  const bottom = useRef<HTMLDivElement>(null);
  useEffect(() => {
    bottom.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [turns]);
  return (
    <aside className="steps">
      <h2>Agent 步驟</h2>
      {turns.length === 0 && <p className="muted">送出問題後，這裡會即時顯示 Agent 每一步：想做什麼、呼叫哪個工具、參數與結果。</p>}
      {turns.map((turn) => {
        const results = new Map<string, Extract<AgentEvent, { type: "tool_result" }>>();
        turn.events.forEach((e) => e.type === "tool_result" && results.set(e.call_id, e));
        return (
          <section key={turn.id} className="turn">
            <div className="turn-q">「{turn.question}」</div>
            {turn.events.map((e, i) => (
              <Step key={i} event={e} results={results} demo={demo} />
            ))}
          </section>
        );
      })}
      <div ref={bottom} />
    </aside>
  );
}
