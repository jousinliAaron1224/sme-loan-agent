// 流程 C 的小元件與中文標籤：進度清單、嚴重度膠囊、差異檢視、問 AI 抽屜。
import { useEffect, useRef, useState } from "react";
import { ChatPanel } from "../components/ChatPanel";
import type { ChatItem, Citation, PendingCard } from "../types";
import type { CpEvent } from "./cpApi";
import type { CaseStatus, Conclusion, Coverage, Severity, VersionDiff } from "./types";

export const DOC_TYPE: Record<string, string> = {
  fund: "基金", credit_card: "信用卡", deposit: "存款", fx: "外幣", insurance: "保險", brand: "一般形象", other: "其他",
};
export const STATUS: Record<CaseStatus, string> = { pending: "待審", ai_done: "AI 初審完成", awaiting_sign: "待核決", signed: "已核決" };
export const CONCLUSION: Record<Conclusion, string> = { approve: "同意", conditional: "修改後同意", reject: "不同意" };
export const COVERAGE: Record<Coverage, string> = { covered: "已涵蓋", partial: "部分涵蓋", missing: "未涵蓋" };
export const SOURCE_LABEL: Record<string, string> = { rule: "規則檢查", ai: "AI 判讀 · 已驗證", "rule+ai": "規則＋AI" };
export const DEPTS = ["法令遵循處", "財富管理部", "行銷企劃部", "數位金融部", "信用卡處", "資訊處", "風險管理部", "企業金融部"];
export const PURPOSES = ["DM", "海報", "社群", "話術稿", "其他"];
export const REG_SOURCES = ["金管會", "公會", "草案預告", "函令", "裁罰", "新聞稿"];
export const C1_STEPS = ["擷取文字", "分類與商品", "程式規則", "查依據", "AI 判讀", "建議改法", "建議結論"];
export const C2_STEPS = ["讀法規", "拆義務", "找內規", "比對", "影響範圍", "修訂建議"];

/** 沒有 review_progress 事件時，用工具名稱推進度（後端事件到了以事件為準） */
export const TOOL_STEP: Record<string, number> = {
  get_review_case: 1, extract_text: 1, classify_document: 2, check_product_facts: 2, run_ad_rules: 3, search_bank_docs: 4,
  add_finding: 5, suggest_rewrite: 6, compose_opinion: 7,
};
export const TOOL_STEP_C2: Record<string, number> = { get_reg_update: 1, extract_text: 1, extract_obligations: 2, find_related_policies: 3, search_bank_docs: 3, assess_coverage: 4, draft_policy_amendment: 6 };

export function SevPill({ s }: { s: Severity }) {
  return <span className={`cp-sev cp-sev-${s.toLowerCase()}`}>{s}</span>;
}

export function conclusionClass(c: Conclusion | null | undefined): string {
  return c === "reject" ? "cp-concl-reject" : c === "conditional" ? "cp-concl-cond" : c === "approve" ? "cp-concl-ok" : "";
}

// ---------- 進度清單 ----------
export type StepState = "todo" | "doing" | "done";

export function initSteps(n: number): StepState[] {
  return Array.from({ length: n }, () => "todo");
}

/** 依事件更新進度（第 step 步開始 → 前面全部打勾） */
export function advance(prev: StepState[], e: CpEvent, toolStep: Record<string, number>): StepState[] {
  let step = 0;
  let done = false;
  if (e.type === "review_progress") {
    step = e.step;
    done = e.done;
  } else if (e.type === "tool_call" && toolStep[e.tool]) {
    step = toolStep[e.tool];
  } else if (e.type === "done" && e.status !== "error") {
    return prev.map(() => "done");
  } else {
    return prev;
  }
  return prev.map((s, i) => (i + 1 < step ? "done" : i + 1 === step ? (done ? "done" : s === "done" ? "done" : "doing") : s));
}

export function Progress({ labels, steps, title }: { labels: string[]; steps: StepState[]; title: string }) {
  const n = steps.filter((s) => s === "done").length;
  return (
    <div className="cp-progress">
      <div className="cp-progress-head">
        <b>{title}</b>
        <span className="muted">{n}／{labels.length}</span>
      </div>
      <ol>
        {labels.map((l, i) => (
          <li key={l} className={`cp-step cp-step-${steps[i] ?? "todo"}`}>
            <span className="cp-step-icon">{steps[i] === "done" ? "✓" : steps[i] === "doing" ? "" : i + 1}</span>
            {l}
          </li>
        ))}
      </ol>
    </div>
  );
}

// ---------- 版本比較 ----------
export function DiffView({ diff }: { diff: VersionDiff }) {
  return (
    <div className="cp-diff">
      <div className="cp-diff-head">
        <span>v{diff.from}</span>
        <span>v{diff.to}</span>
      </div>
      {diff.pages.map((p) => (
        <section key={p.page} className="cp-diff-page">
          <div className="cp-page-no">第 {p.page} 頁</div>
          <div className="cp-diff-cols">
            <div>
              {p.ops.map((o, i) =>
                o.op === "insert" ? null : (
                  <span key={i} className={o.op === "equal" ? "" : "cp-del"}>{o.a}{"\n"}</span>
                ),
              )}
            </div>
            <div>
              {p.ops.map((o, i) =>
                o.op === "delete" ? null : (
                  <span key={i} className={o.op === "equal" ? "" : "cp-ins"}>{o.op === "equal" ? o.a || o.b : o.b}{"\n"}</span>
                ),
              )}
            </div>
          </div>
        </section>
      ))}
    </div>
  );
}

// ---------- 問 AI 抽屜（F-119）：沿用 ChatPanel；不能改結論、不能刪發現 ----------
export function AskDrawer({ context, sessionId, samples, emptyHint, run, onClose, onOpenCitation }: {
  context: string;
  sessionId: string;
  samples: string[];
  emptyHint: string;
  /** 送出一句：parent 負責打 /api/chat 並把事件也記進「AI 步驟」 */
  run: (message: string, onEvent: (e: CpEvent) => void) => Promise<void>;
  onClose: () => void;
  onOpenCitation: (c: Citation) => void;
}) {
  const [items, setItems] = useState<ChatItem[]>([]);
  const [busy, setBusy] = useState(false);
  const nextId = useRef(1);
  const lastSession = useRef(sessionId);
  useEffect(() => {
    if (lastSession.current !== sessionId) {
      lastSession.current = sessionId;
      setItems([]);
    }
  }, [sessionId]);

  const push = (role: ChatItem["role"], text: string, citations?: Citation[]) =>
    setItems((prev) => [...prev, { id: nextId.current++, role, text, citations }]);

  const send = async (text: string) => {
    push("user", text);
    setBusy(true);
    try {
      await run(text, (e) => {
        if (e.type === "message") push("assistant", e.text, e.citations);
        if (e.type === "error") push("error", e.message);
      });
    } catch (err) {
      push("error", (err as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const pending: PendingCard[] = [];
  return (
    <aside className="cp-ask" role="dialog" aria-label="問 AI">
      <div className="cp-ask-head">
        <span>問 AI <span className="muted">目前：{context}</span></span>
        <button className="drawer-close" onClick={onClose} aria-label="關閉">✕</button>
      </div>
      {sessionId ? (
        <ChatPanel items={items} pending={pending} busy={busy} isBusiness={false} onSend={send} onDecide={() => undefined}
          onOpenCitation={onOpenCitation} samples={samples} placeholder="問為什麼、請它改寫一句…" />
      ) : (
        <p className="muted cp-pad">{emptyHint}</p>
      )}
      <p className="cp-ask-foot muted">AI 的改寫只是建議，要在卡片上按「採納」才生效。</p>
    </aside>
  );
}
