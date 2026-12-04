// 複製自 web/src/business/components/Panels.tsx 的 StepView（步驟清單），改了什麼：
// 狀態改成 current／done／stale／locked／stopped（README 23.2.1）；加「停止」原因＋按鈕；最後一步按鈕用 final_label；class 加 g- 前綴。
// 第五份 F-348：不顯示「AI 做了什麼」「依據」收合區（後端照樣產生 ai_did／basis，稽核與 log 照記）。
// 第五份 F-350：中間步驟「下一步」由後端決定（未處理項目不擋）；逐項處理的步驟上方「全部採用建議」（step.bulk → accept_all）；
// 最後一步列出「還有 N 項沒有處理」＋每項「前往處理」，會擋送出的（block）用紅字。
// 第五份 F-349：顯示的文字都經過 lib/displayText。
import { useEffect, useRef, type ReactNode } from "react";
import { displayText } from "../lib/displayText";
import { ComponentList } from "./components";
import type { Basis, Focus, Send, Step } from "./types";

export function StepList({ steps, send, busy, focus, extra }: {
  steps: Step[];
  send: Send;
  busy: boolean;
  focus?: Focus | null;
  /** 第五份 F-348 起不顯示「依據」，留著參數讓舊呼叫端不用改 */
  onOpenBasis?: (b: Basis) => void;
  /** 模組要在某一步多放的東西（例：文件型的 Agent 提問卡），key = step id */
  extra?: Record<string, ReactNode>;
}) {
  return (
    <ol className="g-steps">
      {steps.map((s) => (
        <StepView key={s.id} s={s} send={send} busy={busy} focus={focus?.step_id === s.id ? focus.component_id : undefined} extra={extra?.[s.id]} />
      ))}
    </ol>
  );
}

function StepView({ s, send, busy, focus, extra }: { s: Step; send: Send; busy: boolean; focus?: string; extra?: ReactNode }) {
  const ref = useRef<HTMLLIElement>(null);
  useEffect(() => {
    if (!s.open) return;
    const t = setTimeout(() => ref.current?.scrollIntoView({ behavior: "smooth", block: "start" }), 60);
    return () => clearTimeout(t);
  }, [s.open]);
  const go = () => {
    if (s.can_open && !busy) send("goto", { step: s.id });
  };
  const todo = s.todo ?? [];
  return (
    <li ref={ref} className={`g-step ${s.status}${s.open ? " open" : ""}`} aria-current={s.open ? "step" : undefined}>
      <div className="g-step-h" onClick={go}>
        <span className="g-no">{s.status === "done" ? "✓" : s.no}</span>
        <button type="button" disabled={!s.can_open || busy}>{displayText(s.title)}</button>
        {s.summary && !s.open && <span className="g-sum">｜{displayText(s.summary)}</span>}
        {s.status === "stale" && <span className="g-re">需重新確認</span>}
      </div>
      {s.open && (
        <div className="g-step-b">
          {s.status === "stopped" && (
            <div className="g-stop">
              <span>{displayText(s.stop_reason)}</span>
              {s.stop_actions.map((a) => (
                <button key={a.label} type="button" className="g-btn" disabled={busy} onClick={() => send(a.event, a.value)}>
                  {displayText(a.label)}
                </button>
              ))}
            </div>
          )}
          {s.bulk && (
            <div className="g-row g-bulk">
              <span className="g-grow" />
              <button type="button" className="g-btn" disabled={busy} onClick={() => send("accept_all")}>
                全部採用建議
              </button>
            </div>
          )}
          <ComponentList items={s.components} send={send} focus={focus} busy={busy} />
          {extra}
          {todo.length > 0 && (
            <div className="g-todo">
              <b>還有 {todo.length} 項沒有處理</b>
              <ul>
                {todo.map((t, i) => (
                  <li key={i} className={t.block ? "block" : ""}>
                    <span className="g-grow">{displayText(t.text)}</span>
                    {t.step && t.step !== s.id && (
                      <button type="button" className="g-link" disabled={busy} onClick={() => send("goto", { step: t.step })}>
                        前往處理
                      </button>
                    )}
                  </li>
                ))}
              </ul>
            </div>
          )}
          <div className="g-row g-nav">
            {s.can_back && (
              <button type="button" className="g-btn" disabled={busy} onClick={() => send("back")}>
                回上一步
              </button>
            )}
            <span className="g-grow" />
            {s.final ? (
              <button type="button" className="g-btn primary" disabled={busy || !s.can_next} onClick={() => send("submit")}>
                {s.final_label}
              </button>
            ) : (
              <button type="button" className="g-btn primary" disabled={busy || !s.can_next} onClick={() => send("next")}>
                下一步
              </button>
            )}
          </div>
        </div>
      )}
    </li>
  );
}
