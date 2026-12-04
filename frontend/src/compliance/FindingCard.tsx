// 發現事項卡片（README 15.2.1）：嚴重度、來源、原文片段＋頁碼、一句說明、建議改法＋複檢、採納／自己改／不採納／看依據。
import { useState } from "react";
import { SevPill, SOURCE_LABEL } from "./parts";
import type { CpFinding } from "./types";

const CATEGORY: Record<string, string> = {
  misleading: "語意誤導", implied_guarantee: "隱含保證", unfair_comparison: "不當比較", edu_promotion: "藉金融教育推銷",
  vulnerable_target: "對弱勢客群不當", other: "其他",
};
const DECISION: Record<string, string> = { accept: "已採納", edit: "已自己改", reject: "不採納" };

export function FindingCard({ f, active, locked, busy, onFocus, onDecide, onBasis }: {
  f: CpFinding;
  active: boolean;
  locked: boolean;
  busy: boolean;
  onFocus: () => void;
  onDecide: (body: { decision: "accept" | "edit" | "reject" | "pending"; text?: string; reason?: string }) => Promise<boolean>;
  onBasis: (id: string) => void;
}) {
  const [open, setOpen] = useState<"" | "edit" | "reject">("");
  const [text, setText] = useState(f.decision_text || f.suggestion);
  const [reason, setReason] = useState(f.reason);
  const [detail, setDetail] = useState(false);
  const off = locked || busy;

  const decide = async (body: Parameters<typeof onDecide>[0]) => {
    if (await onDecide(body)) setOpen("");
  };

  return (
    <article id={`cp-card-${f.finding_id}`} className={`cp-card cp-card-${f.severity.toLowerCase()}${active ? " cp-card-active" : ""}${f.decision !== "pending" ? " cp-card-handled" : ""}`}>
      <header className="cp-card-head" onClick={onFocus}>
        <SevPill s={f.severity} />
        <b className="cp-card-title">{f.rule_id ?? CATEGORY[f.category ?? ""] ?? "AI 判讀"}　{f.message}</b>
        <span className={`cp-src cp-src-${f.source.replace("+", "")}`}>{SOURCE_LABEL[f.source] ?? f.source}</span>
      </header>
      <button className="cp-quote" onClick={onFocus} title="在文件上找到這段">
        {f.quote ? <>「{f.quote}」</> : <span className="muted">（文件缺漏）</span>}
        <span className="cp-page-tag">第 {f.page} 頁</span>
      </button>
      {f.suggestion && (
        <div className="cp-suggest">
          <span className="cp-suggest-k">建議</span>
          <span className="cp-suggest-v">{f.suggestion}</span>
          {f.recheck.status === "ok" && <span className="cp-recheck ok">✓ 已複檢</span>}
          {f.recheck.status === "fail" && <span className="cp-recheck fail" title={(f.recheck.rules ?? []).join("、")}>⚠ 仍有問題{f.recheck.rules?.length ? `（${f.recheck.rules.join("、")}）` : ""}</span>}
        </div>
      )}
      {f.decision !== "pending" && (
        <div className={`cp-decided cp-decided-${f.decision}`}>
          {DECISION[f.decision]}
          {f.decision === "edit" && f.decision_text ? `：${f.decision_text}` : ""}
          {f.decision === "reject" && f.reason ? `：${f.reason}` : ""}
          {!locked && <button className="cp-link" disabled={off} onClick={() => decide({ decision: "pending" })}>復原</button>}
        </div>
      )}
      {open === "edit" && (
        <div className="cp-inline-form">
          <textarea value={text} rows={2} onChange={(e) => setText(e.target.value)} aria-label="自己改的文字" />
          <div className="cp-row">
            <button className="cp-btn" onClick={() => setOpen("")}>取消</button>
            <button className="cp-btn cp-btn-primary" disabled={off || !text.trim()} onClick={() => decide({ decision: "edit", text: text.trim() })}>存檔並複檢</button>
          </div>
        </div>
      )}
      {open === "reject" && (
        <div className="cp-inline-form">
          <textarea value={reason} rows={2} placeholder="不採納的理由（必填，會記進稽核紀錄）" onChange={(e) => setReason(e.target.value)} aria-label="不採納理由" />
          <div className="cp-row">
            <button className="cp-btn" onClick={() => setOpen("")}>取消</button>
            <button className="cp-btn cp-btn-primary" disabled={off || !reason.trim()} onClick={() => decide({ decision: "reject", reason: reason.trim() })}>確定不採納</button>
          </div>
        </div>
      )}
      {detail && (
        <div className="cp-detail">
          {f.explanation && <p>{f.explanation}</p>}
          <div className="cp-chips">
            {f.basis.map((b) => (
              <button key={b} className="cite" onClick={() => onBasis(b)}>{b}</button>
            ))}
            {!f.basis.length && <span className="muted">沒有附依據段落</span>}
          </div>
        </div>
      )}
      <footer className="cp-card-actions">
        <button className="cp-btn cp-btn-primary" disabled={off || !f.suggestion || f.decision === "accept"} onClick={() => decide({ decision: "accept" })}>採納</button>
        <button className="cp-btn" disabled={off} onClick={() => setOpen(open === "edit" ? "" : "edit")}>自己改</button>
        <button className="cp-btn" disabled={off} onClick={() => setOpen(open === "reject" ? "" : "reject")}>不採納</button>
        <button className="cp-btn cp-btn-ghost" onClick={() => { setDetail(!detail); if (!detail && f.basis[0]) onBasis(f.basis[0]); }}>看依據</button>
      </footer>
    </article>
  );
}
