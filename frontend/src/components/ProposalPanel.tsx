import { useState } from "react";
import { api } from "../api";
import type { Citation, Proposal, ProposalSection } from "../types";
import { CitedText } from "./CitedText";
import { DataView } from "./DataView";

// 右側「建議書」分頁（F-26）：即時預覽；程式產生的表格＋Agent 寫的文字；理專可以直接改文字，改完自動重跑檢查。

function SectionView({ s, proposal, onOpenCitation, onChanged, readOnly }: {
  s: ProposalSection;
  readOnly?: boolean;
  proposal: Proposal;
  onOpenCitation: (c: Citation) => void;
  onChanged: (p: Proposal, msg: string) => void;
}) {
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(s.text);
  const [saving, setSaving] = useState(false);
  const citations: Citation[] = Object.values(proposal.citations).map((p) => ({ id: p.id, valid: true, passage: p }));
  const save = async () => {
    setSaving(true);
    try {
      const r = await api.patchSection(proposal.proposal_id, s.section_id, draft, proposal.kind);
      const c = r.compliance;
      const msg = c ? `已重新檢查：BLOCK ${c.block_count}、WARN ${c.warn_count}` : "已儲存";
      onChanged(r.proposal, r.section.problems.length ? `${msg}；這段有問題：${r.section.problems.map((p) => p.message).join("；")}` : msg);
      setEditing(false);
    } catch (e) {
      onChanged(proposal, `儲存失敗：${(e as Error).message}`);
    } finally {
      setSaving(false);
    }
  };
  const hasData = s.data && Object.keys(s.data).length > 0 && !["s1_profile"].includes(s.section_id);
  return (
    <section className={`p-section p-${s.section_id}${s.check?.problems?.length ? " p-section-problem" : ""}`}>
      <h4>
        {s.title}
        {s.updated_by === "advisor" && <span className="tag tag-ok">理專修改</span>}
        {s.addresses.length > 0 && <span className="tag">說明 {s.addresses.join("、")}</span>}
      </h4>
      {s.section_id === "s1_profile" && s.data && Object.keys(s.data).length > 0 && <DataView data={s.data} />}
      {hasData && (
        <details className="p-data">
          <summary>程式計算結果</summary>
          <DataView data={s.data} />
        </details>
      )}
      {editing ? (
        <div className="p-edit">
          <textarea value={draft} onChange={(e) => setDraft(e.target.value)} rows={5} />
          <button className="btn-primary" disabled={saving} onClick={save}>
            儲存並重新檢查
          </button>
          <button className="btn-secondary" disabled={saving} onClick={() => setEditing(false)}>
            取消
          </button>
        </div>
      ) : (
        <>
          {s.text ? (
            <p className="p-text">
              <CitedText text={s.text} citations={citations} onOpen={onOpenCitation} />
            </p>
          ) : (
            s.writable && <p className="muted">（Agent 還沒寫這一段）</p>
          )}
          {s.writable && !proposal.locked && !readOnly && (
            <button className="link-button" onClick={() => { setDraft(s.text); setEditing(true); }}>
              ✎ 修改這一段
            </button>
          )}
        </>
      )}
      {s.check?.problems?.length ? (
        <ul className="p-problems">{s.check.problems.map((p, i) => <li key={i}>{p.message}</li>)}</ul>
      ) : null}
    </section>
  );
}

// 匯出 PDF（瀏覽器列印）：頁首客戶與文件編號、頁尾警語與頁碼，用 @page 邊距區塊（每頁都會印）
const cssText = (s: string) => `"${s.replace(/["\\\n]/g, " ")}"`;
function printPageStyle(p: Proposal): string {
  const credit = p.kind === "credit";
  const head = `示範銀行 ${credit ? "授信報告" : "投資建議書"}・${p.client_name}・文件編號 ${p.proposal_id}・${p.status_label}`;
  const foot = credit
    ? "本授信報告由 AI 輔助產生，經 RM 審閱；內容為建議，不代表核貸決定。資料皆為虛構的模擬資料。"
    : "本建議書由 AI 輔助產生，經理財專員審閱。投資有風險，過去績效不代表未來表現。資料皆為虛構的示範資料。";
  return `@page { @top-left { content: ${cssText(head)}; font-size: 9pt; color: #444; }
    @bottom-left { content: ${cssText(foot)}; font-size: 8pt; color: #666; } }`;
}

// 客戶版：只印「客戶版摘要」那一段；高齡客戶用大字級（F-29）
function printClientVersion(p: Proposal) {
  const profile = p.sections.find((s) => s.section_id === "s1_profile")?.data ?? {};
  const classes = ["print-client", ...(profile.is_elderly ? ["print-large"] : [])];
  document.body.classList.add(...classes);
  const cleanup = () => {
    document.body.classList.remove(...classes);
    window.removeEventListener("afterprint", cleanup);
  };
  window.addEventListener("afterprint", cleanup);
  window.print();
}

function CreditNote({ proposal }: { proposal: Proposal }) {
  const r = proposal.review as Proposal["review"] & { conditions?: string[] };
  const when = r.reviewed_at?.replace("T", " ");
  if (proposal.status === "returned")
    return <div className="review-note review-returned"><b>審查部退件</b>（{r.reviewer}，{when}）：{r.comment}</div>;
  if (proposal.status === "approved")
    return <div className="review-note review-approved"><b>審查部核准</b>（{r.reviewer}，{when}）{r.comment ? `：${r.comment}` : ""}</div>;
  if (proposal.status === "conditional")
    return (
      <div className="review-note review-approved">
        <b>審查部附條件核准</b>（{r.reviewer}，{when}）：{(r.conditions ?? []).join("；")}
      </div>
    );
  if (proposal.status === "pending_review")
    return <div className="review-note">已送審查部（{r.submitted_at?.replace("T", " ")}），等待審查部決定；報告已鎖定。</div>;
  return null;
}

function ReviewNote({ proposal }: { proposal: Proposal }) {
  if (proposal.kind === "credit") return <CreditNote proposal={proposal} />;
  const r = proposal.review;
  if (proposal.status === "returned")
    return (
      <div className="review-note review-returned">
        <b>主管退回</b>（{r.reviewer}，{r.reviewed_at?.replace("T", " ")}）：{r.comment}
        <div className="muted">請依意見修改（可以直接改段落，或請 Agent 修改），重新合規檢查後再送出。</div>
      </div>
    );
  if (proposal.status === "approved")
    return (
      <div className="review-note review-approved">
        <b>主管已核准</b>（{r.reviewer}，{r.reviewed_at?.replace("T", " ")}）{r.comment ? `：${r.comment}` : ""}
      </div>
    );
  if (proposal.status === "pending_review")
    return <div className="review-note">已送出主管覆核（{r.submitted_at?.replace("T", " ")}），等待主管決定；建議書已鎖定。</div>;
  return null;
}

export function ProposalPanel({ proposal, onOpenCitation, onChanged, readOnly,
  emptyText = "還沒有建議書。選一位客戶，請 Agent「幫我準備這位客戶下週面談的建議書」。" }: {
  readOnly?: boolean;
  emptyText?: string;
  proposal: Proposal | null;
  onOpenCitation: (c: Citation) => void;
  onChanged: (p: Proposal, msg: string) => void;
}) {
  if (!proposal) return <div className="panel-pad muted">{emptyText}</div>;
  const latest = proposal.compliance_history[proposal.compliance_history.length - 1];
  return (
    <div className="panel-pad proposal">
      <style>{printPageStyle(proposal)}</style>
      <div className="p-head">
        <span className={`status status-${proposal.status}`}>{proposal.status_label}</span>
        <span className="muted">{proposal.proposal_id}</span>
        {latest && (
          <span className={`round ${latest.block_count ? "round-block" : "round-ok"}`}>
            合規：BLOCK {latest.block_count}・WARN {latest.warn_count}
          </span>
        )}
        <button className="btn-secondary" onClick={() => window.print()}>匯出 PDF／列印</button>
        {proposal.sections.some((s) => s.section_id === "client_summary" && s.text) && (
          <button className="btn-secondary" onClick={() => printClientVersion(proposal)}>列印客戶版</button>
        )}
      </div>
      <ReviewNote proposal={proposal} />
      {proposal.sections.map((s) => (
        <SectionView key={`${s.section_id}-${s.text.length}-${s.updated_by}`} s={s} proposal={proposal}
          onOpenCitation={onOpenCitation} onChanged={onChanged} readOnly={readOnly} />
      ))}
    </div>
  );
}
