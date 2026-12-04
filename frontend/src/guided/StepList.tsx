// 複製自 web/src/business/components/Panels.tsx 的 StepView（步驟清單），改了什麼：
// 狀態改成 current／done／stale／locked／stopped（README 23.2.1）；加「停止」原因＋按鈕、每步底下「AI 做了什麼」「依據」收合區（F-282）；
// 「下一步」在必填未完成前是灰的，不另寫提示；最後一步按鈕用 final_label；class 加 g- 前綴。
import { useEffect, useRef, type ReactNode } from "react";
import { ComponentList } from "./components";
import { AiDid } from "./Fold";
import type { Basis, Focus, Send, Step } from "./types";

export function StepList({ steps, send, busy, focus, onOpenBasis, extra }: {
  steps: Step[];
  send: Send;
  busy: boolean;
  focus?: Focus | null;
  onOpenBasis?: (b: Basis) => void;
  /** 模組要在某一步多放的東西（例：文件型的 Agent 提問卡），key = step id */
  extra?: Record<string, ReactNode>;
}) {
  return (
    <ol className="g-steps">
      {steps.map((s) => (
        <StepView key={s.id} s={s} send={send} busy={busy} focus={focus?.step_id === s.id ? focus.component_id : undefined} onOpenBasis={onOpenBasis} extra={extra?.[s.id]} />
      ))}
    </ol>
  );
}

function StepView({ s, send, busy, focus, onOpenBasis, extra }: { s: Step; send: Send; busy: boolean; focus?: string; onOpenBasis?: (b: Basis) => void; extra?: ReactNode }) {
  const ref = useRef<HTMLLIElement>(null);
  useEffect(() => {
    if (!s.open) return;
    const t = setTimeout(() => ref.current?.scrollIntoView({ behavior: "smooth", block: "start" }), 60);
    return () => clearTimeout(t);
  }, [s.open]);
  const go = () => {
    if (s.can_open && !busy) send("goto", { step: s.id });
  };
  return (
    <li ref={ref} className={`g-step ${s.status}${s.open ? " open" : ""}`} aria-current={s.open ? "step" : undefined}>
      <div className="g-step-h" onClick={go}>
        <span className="g-no">{s.status === "done" ? "✓" : s.no}</span>
        <button type="button" disabled={!s.can_open || busy}>{s.title}</button>
        {s.summary && !s.open && <span className="g-sum">｜{s.summary}</span>}
        {s.status === "stale" && <span className="g-re">需重新確認</span>}
      </div>
      {s.open && (
        <div className="g-step-b">
          {s.status === "stopped" && (
            <div className="g-stop">
              <span>{s.stop_reason}</span>
              {s.stop_actions.map((a) => (
                <button key={a.label} type="button" className="g-btn" disabled={busy} onClick={() => send(a.event, a.value)}>
                  {a.label}
                </button>
              ))}
            </div>
          )}
          <ComponentList items={s.components} send={send} focus={focus} />
          {extra}
          <AiDid lines={s.ai_did} basis={s.basis} onOpenBasis={onOpenBasis} />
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
