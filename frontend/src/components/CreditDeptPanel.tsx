import { useCallback, useEffect, useState } from "react";
import { api } from "../api";
import type { AuditEntry, Citation, CreditQueueRow, Proposal } from "../types";
import { CompliancePanel } from "./CompliancePanel";
import { ProposalPanel } from "./ProposalPanel";
import { ReviewQuestionsPanel } from "./ReviewQuestionsPanel";

// 流程 A 審查部（F-70，P1）：左邊待審清單；中間授信報告（唯讀）；右邊核准／附條件核准（必填條件）／退件（必填意見）、
// 合規檢查、AI 審查員提問與 RM 回覆、稽核紀錄（只增不改）。核貸決定只能由人在這裡做（鐵律 13）。

const ACTION_LABELS: Record<string, string> = {
  submit: "送審", approve: "核准", conditional: "附條件核准", return: "退件",
  edit_section: "RM 修改段落", answer_review: "RM 回覆審查員",
};

export function CreditDeptPanel({ onOpenCitation, onDecided }: {
  onOpenCitation: (c: Citation) => void;
  onDecided: (p: Proposal) => void;
}) {
  const [rows, setRows] = useState<CreditQueueRow[]>([]);
  const [selected, setSelected] = useState("");
  const [report, setReport] = useState<Proposal | null>(null);
  const [audit, setAudit] = useState<AuditEntry[]>([]);
  const [comment, setComment] = useState("");
  const [conditions, setConditions] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const load = useCallback(async (rid: string) => {
    setSelected(rid);
    setError("");
    const [r, a] = await Promise.all([api.creditReport(rid), api.creditAudit(rid)]);
    setReport(r);
    setAudit(a);
  }, []);

  const refresh = useCallback(async () => {
    const q = await api.creditQueue();
    setRows(q);
    if (!selected && q.length) load(q[0].report_id);
  }, [load, selected]);

  useEffect(() => {
    refresh().catch(() => setRows([]));
  }, [refresh]);

  const decide = async (decision: "approve" | "conditional" | "return") => {
    if (!report) return;
    const conds = conditions.split("\n").map((c) => c.trim()).filter(Boolean);
    if (decision === "return" && !comment.trim()) return setError("退件一定要寫意見。");
    if (decision === "conditional" && conds.length === 0) return setError("附條件核准一定要寫條件（一行一條）。");
    setBusy(true);
    try {
      const r = await api.creditDecision(report.proposal_id, decision, comment, conds);
      setReport(r.proposal);
      setAudit(r.audit);
      setComment("");
      setConditions("");
      setError("");
      onDecided(r.proposal);
      setRows(await api.creditQueue());
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="review-layout">
      <aside className="client-list">
        <h2>待審案件</h2>
        {rows.length === 0 && <p className="muted">目前沒有送審的授信報告。切回「RM」身分，請 Agent 做一份授信報告並送審。</p>}
        {rows.map((r) => (
          <button key={r.report_id} className={`client-item${r.report_id === selected ? " active" : ""}`}
            onClick={() => load(r.report_id)}>
            <span className="client-name">
              {r.case_id} {r.borrower_name}
              <span className={`tag status-${r.status}`}>{r.status_label}</span>
            </span>
            <span className="client-meta">
              建議 {r.amount ? `${(r.amount / 10000).toLocaleString("zh-TW")} 萬` : "—"}・評等 {r.rating ?? "—"}・{r.approval_level ?? ""}
            </span>
          </button>
        ))}
      </aside>
      <div className="side-scroll review-doc">
        <ProposalPanel proposal={report} readOnly onOpenCitation={onOpenCitation} onChanged={() => undefined}
          emptyText="選左邊的案件查看授信報告。" />
      </div>
      <div className="side-scroll review-side">
        {report && (
          <div className="panel-pad">
            <h3>審查部決定</h3>
            {report.status === "pending_review" ? (
              <>
                <p className="muted">
                  RM：{report.advisor_name}・送審時間 {report.review.submitted_at?.replace("T", " ")}
                  {report.review.note ? `・備註：${report.review.note}` : ""}
                </p>
                <textarea className="review-comment" rows={2} value={comment} placeholder="意見（退件時必填）"
                  onChange={(e) => setComment(e.target.value)} />
                <textarea className="review-comment" rows={2} value={conditions} placeholder="附帶條件（附條件核准時必填，一行一條）"
                  onChange={(e) => setConditions(e.target.value)} />
                <div>
                  <button className="btn-primary" disabled={busy} onClick={() => decide("approve")}>核准</button>
                  <button className="btn-secondary" disabled={busy} onClick={() => decide("conditional")}>附條件核准</button>
                  <button className="btn-secondary" disabled={busy} onClick={() => decide("return")}>退件給 RM</button>
                </div>
              </>
            ) : (
              <p className="muted">這份報告目前是「{report.status_label}」，不需要審查。</p>
            )}
            {error && <p className="p-problems">{error}</p>}
          </div>
        )}
        <CompliancePanel proposal={report} onOpenDoc={() => undefined} />
        <ReviewQuestionsPanel proposal={report && { ...report, locked: true }} onChanged={() => undefined} />
        {audit.length > 0 && (
          <div className="panel-pad">
            <h3>稽核紀錄（只增不改）</h3>
            <ul className="audit-list">
              {audit.map((a, i) => (
                <li key={i}>
                  <span className="muted">{a.at.replace("T", " ")}</span> {a.actor}：{ACTION_LABELS[a.action] ?? a.action}
                  {typeof a.detail.comment === "string" && a.detail.comment ? `（${a.detail.comment}）` : ""}
                </li>
              ))}
            </ul>
          </div>
        )}
      </div>
    </div>
  );
}
