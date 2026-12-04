// 右欄摘要：名單、預估、預算、投報、法遵、主管；「AI 產生企劃」的進度清單（打勾）；細節收在「AI 步驟」
import { StepsPanel, type Turn } from "../components/StepsPanel";
import { href } from "../router";
import type { Campaign } from "./types";
import { COMPLIANCE_TONE, num, pct, wan } from "./labels";

export function MkSummary({ campaign, turns }: { campaign: Campaign | null; turns: Turn[] }) {
  if (!campaign) return <aside className="mk-right" />;
  const c = campaign;
  const e = c.estimate;
  const rows: [string, string][] = [
    ["名單", c.funnel ? `${num(c.funnel.final)} 人` : "—"],
    ["預估回應", e ? pct(e.response_rate) : "—"],
    ["預估轉換", e ? pct(e.conversion_rate) : "—"],
    ["預估新增資產", e ? wan(e.new_aum) : "—"],
    ["預算", wan(c.goal.budget)],
    ["預估投報", e ? pct(e.roi) : "—"],
  ];
  const done = c.progress.filter((p) => p.state === "done").length;
  return (
    <aside className="mk-right">
      <h3 className="mk-h">摘要</h3>
      <dl className="mk-kpi">
        {rows.map(([k, v]) => (
          <div key={k}>
            <dt>{k}</dt>
            <dd>{v}</dd>
          </div>
        ))}
      </dl>
      {e?.low_sample && <div className="mk-warn-line">樣本少，參考用</div>}
      <div className="mk-status">
        <span>法遵</span>
        <span className={`mk-chip-s mk-tone-${COMPLIANCE_TONE[c.compliance.status]}`}>{c.compliance.status_label}</span>
        {c.compliance.case_id && (
          <a className="mk-link" href={href("compliance", { case: c.compliance.case_id })}>
            {c.compliance.case_id}
          </a>
        )}
      </div>
      <div className="mk-status">
        <span>主管</span>
        <span className={`mk-chip-s mk-tone-${c.approval.status === "approved" ? "ok" : c.approval.status === "pending" ? "warn" : c.approval.status === "rejected" ? "block" : "muted"}`}>
          {c.approval.status_label}
        </span>
      </div>

      <h3 className="mk-h">
        AI 進度 <span className="mk-muted">{done}/{c.progress.length || 7}</span>
      </h3>
      <ol className="mk-progress">
        {c.progress.map((p) => (
          <li key={p.no} className={`mk-p-${p.state}`}>
            <span className="mk-p-ic">{p.state === "done" ? "✓" : p.state === "running" ? "" : p.state === "error" ? "!" : p.no}</span>
            {p.label}
          </li>
        ))}
      </ol>
      <details className="mk-details mk-ai-steps">
        <summary>AI 步驟（工具與參數）</summary>
        <StepsPanel turns={turns} />
      </details>
    </aside>
  );
}
