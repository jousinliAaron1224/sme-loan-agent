import { useCallback, useEffect, useState } from "react";
import { api } from "../api";
import type { AuditEntry, Citation, Proposal, ReviewRow } from "../types";
import { CompliancePanel } from "./CompliancePanel";
import { ProposalPanel } from "./ProposalPanel";

// 主管覆核（F-28）：左邊待覆核清單；中間建議書（唯讀）；右邊合規檢查、核准／退回（退回必填意見）、稽核紀錄。

const ACTION_LABELS: Record<string, string> = {
  submit: "送出覆核", approve: "核准", return: "退回", edit_section: "理專修改段落",
};

export function ReviewPanel({ onOpenCitation, onOpenDoc, onDecided }: {
  onOpenCitation: (c: Citation) => void;
  onOpenDoc: (docId: string) => void;
  onDecided: (p: Proposal) => void;
}) {
  const [rows, setRows] = useState<ReviewRow[]>([]);
  const [selected, setSelected] = useState("");
  const [proposal, setProposal] = useState<Proposal | null>(null);
  const [audit, setAudit] = useState<AuditEntry[]>([]);
  const [comment, setComment] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const load = useCallback(async (pid: string) => {
    setSelected(pid);
    setError("");
    setComment("");
    const [p, a] = await Promise.all([api.proposal(pid), api.audit(pid)]);
    setProposal(p);
    setAudit(a);
  }, []);

  const refresh = useCallback(async () => {
    const q = await api.reviewQueue();
    setRows(q);
    if (!selected && q.length) load(q[0].proposal_id);
  }, [load, selected]);

  useEffect(() => {
    refresh().catch(() => setRows([]));
  }, [refresh]);

  const decide = async (decision: "approve" | "return") => {
    if (!proposal) return;
    if (decision === "return" && !comment.trim()) {
      setError("退回一定要寫意見，讓理專與 Agent 知道要改什麼。");
      return;
    }
    setBusy(true);
    try {
      const r = await api.review(proposal.proposal_id, decision, comment);
      setProposal(r.proposal);
      setAudit(r.audit);
      setComment("");
      setError("");
      onDecided(r.proposal);
      setRows(await api.reviewQueue());
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="review-layout">
      <aside className="client-list">
        <h2>待覆核</h2>
        {rows.length === 0 && <p className="muted">目前沒有送出的建議書。切回「理專」身分，請 Agent 做一份建議書並送出覆核。</p>}
        {rows.map((r) => (
          <button key={r.proposal_id} className={`client-item${r.proposal_id === selected ? " active" : ""}`}
            onClick={() => load(r.proposal_id)}>
            <span className="client-name">
              {r.client_name}
              <span className={`tag status-${r.status}`}>{r.status_label}</span>
            </span>
            <span className="client-meta">
              {r.proposal_id}・PRR {r.prr ?? "—"}・WARN {r.warn_count ?? 0}
            </span>
          </button>
        ))}
      </aside>
      <div className="side-scroll review-doc">
        <ProposalPanel proposal={proposal} readOnly onOpenCitation={onOpenCitation} onChanged={() => undefined} />
      </div>
      <div className="side-scroll review-side">
        {proposal && (
          <div className="panel-pad">
            <h3>覆核決定</h3>
            {proposal.status === "pending_review" ? (
              <>
                <p className="muted">
                  理專：{proposal.advisor_name}・送出時間 {proposal.review.submitted_at?.replace("T", " ")}
                  {proposal.review.note ? `・備註：${proposal.review.note}` : ""}
                </p>
                <textarea className="review-comment" rows={3} value={comment} placeholder="意見（退回時必填）"
                  onChange={(e) => setComment(e.target.value)} />
                <div>
                  <button className="btn-primary" disabled={busy} onClick={() => decide("approve")}>核准</button>
                  <button className="btn-secondary" disabled={busy} onClick={() => decide("return")}>退回給理專</button>
                </div>
              </>
            ) : (
              <p className="muted">這份建議書目前是「{proposal.status_label}」，不需要覆核。</p>
            )}
            {error && <p className="p-problems">{error}</p>}
          </div>
        )}
        <CompliancePanel proposal={proposal} onOpenDoc={onOpenDoc} />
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
