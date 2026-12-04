import { useState } from "react";
import { api } from "../api";
import type { Proposal, ReviewQuestion } from "../types";

// 流程 A 右側「審查員提問」分頁（F-64、F-67）：AI 審查員的題目逐題顯示，RM 直接回覆。
// 只有 RM 能回覆（鐵律 14）；回覆後後端自動重跑合規檢查（high 沒回覆 → R-C12 BLOCK）。

const SEVERITY_LABEL = { high: "高", medium: "中", low: "低" } as const;

function evidenceText(v: unknown): string {
  if (typeof v === "number") return Math.abs(v) >= 1000 ? `NT$${Math.round(v).toLocaleString("zh-TW")}` : String(v);
  return String(v ?? "");
}

function QuestionCard({ q, proposal, onChanged }: {
  q: ReviewQuestion;
  proposal: Proposal;
  onChanged: (p: Proposal, msg: string) => void;
}) {
  const [draft, setDraft] = useState("");
  const [saving, setSaving] = useState(false);
  const submit = async () => {
    if (!draft.trim()) return;
    setSaving(true);
    try {
      const r = await api.creditAnswer(proposal.proposal_id, q.question_id, draft);
      const c = r.compliance;
      onChanged(r.proposal, `已回覆 ${q.question_id}` + (c ? `；已重新檢查：BLOCK ${c.block_count}、WARN ${c.warn_count}` : ""));
      setDraft("");
    } catch (e) {
      onChanged(proposal, `回覆失敗：${(e as Error).message}`);
    } finally {
      setSaving(false);
    }
  };
  const section = proposal.sections.find((s) => s.section_id === q.section_id);
  return (
    <div className={`rq rq-${q.severity}${q.answer ? " rq-answered" : ""}`}>
      <div className="rq-head">
        <b>{q.question_id}</b>
        <span className={`sev sev-${q.severity}`}>{SEVERITY_LABEL[q.severity]}・{q.severity}</span>
        {section && <span className="muted">對應：{section.title}</span>}
      </div>
      <div className="rq-question">{q.question}</div>
      {q.evidence?.length > 0 && (
        <ul className="rq-evidence">
          {q.evidence.map((e, i) => (
            <li key={i}>{e.label}：<b>{evidenceText(e.value)}</b></li>
          ))}
        </ul>
      )}
      {q.answer ? (
        <div className="rq-answer">
          <span className="muted">RM 回覆（{q.answered_at?.replace("T", " ")}）：</span>
          {q.answer}
        </div>
      ) : proposal.locked ? (
        <div className="muted">報告已鎖定</div>
      ) : (
        <div className="rq-form">
          <textarea value={draft} rows={3} disabled={saving} placeholder="RM 的查證與回覆（只有 RM 能回覆，AI 不能代答）"
            onChange={(e) => setDraft(e.target.value)} />
          <button className="btn-confirm" disabled={saving || !draft.trim()} onClick={submit}>回覆</button>
        </div>
      )}
    </div>
  );
}

export function ReviewQuestionsPanel({ proposal, onChanged }: {
  proposal: Proposal | null;
  onChanged: (p: Proposal, msg: string) => void;
}) {
  const qs = proposal?.review_questions ?? [];
  if (!proposal || qs.length === 0)
    return (
      <div className="panel-pad muted">
        AI 審查員還沒有提問。報告的合規檢查沒有 BLOCK 之後，Agent 會請 AI 審查員（獨立、只讀）審查，題目會出現在這裡。
      </div>
    );
  const highLeft = qs.filter((q) => q.severity === "high" && !q.answer).length;
  return (
    <div className="panel-pad">
      <div className={`review-note${highLeft ? " review-returned" : " review-approved"}`}>
        AI 審查員提出 {qs.length} 題；{highLeft ? `還有 ${highLeft} 題 high 沒回覆，回覆完才能送審。` : "high 問題都已回覆。"}
        <div className="muted">審查員只讀報告與分析結果，看不到撰寫 Agent 的對話；回覆只能由 RM 填寫。</div>
      </div>
      {qs.map((q) => (
        <QuestionCard key={`${q.question_id}-${q.answer ?? ""}`} q={q} proposal={proposal} onChanged={onChanged} />
      ))}
    </div>
  );
}
