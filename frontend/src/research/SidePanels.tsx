// 右欄分頁（README 17.5）：進度｜資料｜觀點｜審稿意見｜檢查。卡片式、一句話，細節收在「看依據」。
import { useState } from "react";
import type { AssetClass, HouseViewRow, ResearchReport, RsReviewQuestion, Stance } from "./types";
import { STANCE_LABEL } from "./types";

const pct = (x: number | null) => (x === null ? "—" : `${x > 0 ? "+" : x < 0 ? "−" : ""}${Math.abs(x * 100).toFixed(1)}%`);

export interface ProgressStep {
  step: number;
  label: string;
  done: boolean;
}

/** 按鈕按下後的進度清單（逐項打勾） */
export function ProgressList({ title, plan, steps, running }: { title: string; plan: string[]; steps: ProgressStep[]; running: boolean }) {
  const byStep = new Map(steps.map((s) => [s.step, s]));
  return (
    <div className="rs-progress">
      <div className="rs-progress-title">{title}{running ? "（進行中）" : "（完成）"}</div>
      <ol>
        {plan.map((label, i) => {
          const s = byStep.get(i + 1);
          const state = s?.done ? "done" : s ? "run" : "wait";
          return (
            <li key={i} className={`rs-ps rs-ps-${state}`}>
              <span className="rs-ps-icon">{state === "done" ? "✓" : state === "run" ? "…" : i + 1}</span>
              {s?.label ?? label}
            </li>
          );
        })}
      </ol>
    </div>
  );
}

export function DataTab({ report }: { report: ResearchReport }) {
  if (!report.snapshot.length) return <div className="rs-empty">按「AI 起草」後，市場快照、顯著變動與新聞會出現在這裡。</div>;
  return (
    <div className="rs-tab">
      <h4>顯著變動 <span className="muted">超過 2σ（工程預設）</span></h4>
      {report.moves.map((m) => (
        <div key={m.move_id} className="rs-card rs-card-move">
          <div className="rs-card-head"><b>{m.name}</b><span className="rs-big">{pct(m.ret_1m)}</span>{m.z !== null && <span className="rs-pill">{m.z > 0 ? "+" : ""}{m.z.toFixed(1)}σ</span>}</div>
          <div className="rs-card-msg">{m.message}</div>
        </div>
      ))}
      <h4>市場快照 <span className="muted">基準日 {report.as_of}</span></h4>
      <table className="rs-table rs-table-sm">
        <thead><tr><th>指數</th><th>11 月</th><th>年初至今</th><th>波動</th></tr></thead>
        <tbody>
          {report.snapshot.map((s) => (
            <tr key={s.index_id}><td>{s.name.replace("示範", "")}</td><td className={s.ret_1m < 0 ? "rs-neg" : ""}>{pct(s.ret_1m)}</td><td>{pct(s.ret_ytd)}</td><td>{(s.vol_1y * 100).toFixed(1)}%</td></tr>
          ))}
        </tbody>
      </table>
      <h4>新聞與事件 <span className="muted">✓＝本報告有引用</span></h4>
      <ul className="rs-list">
        {report.news.map((n) => (
          <li key={n.news_id} title={n.body}><span className={n.cited ? "rs-ok" : "rs-dim"}>{n.cited ? "✓" : "○"}</span> <code>{n.news_id}</code> {n.title}</li>
        ))}
      </ul>
      <h4>總經</h4>
      <ul className="rs-list">
        {report.macro.map((m) => (
          <li key={m.indicator_id}><span className={m.cited ? "rs-ok" : "rs-dim"}>{m.cited ? "✓" : "○"}</span> <code>{m.indicator_id}</code> {m.name} <b>{m.latest}{m.unit}</b> <span className="muted">前值 {m.previous}{m.unit}</span></li>
        ))}
      </ul>
    </div>
  );
}

function HouseRow({ row, editable, onSave }: { row: HouseViewRow; editable: boolean; onSave: (asset: AssetClass, body: { stance: Stance; reason: string; evidence: string[] }) => Promise<void> }) {
  const [edit, setEdit] = useState(false);
  const [stance, setStance] = useState<Stance>(row.stance);
  const [reason, setReason] = useState(row.reason);
  const [ev, setEv] = useState(row.evidence.join("、"));
  const [err, setErr] = useState("");
  const save = async () => {
    setErr("");
    try {
      await onSave(row.asset, { stance, reason, evidence: ev.split(/[、,，\s]+/).filter(Boolean) });
      setEdit(false);
    } catch (e) {
      setErr((e as Error).message);
    }
  };
  return (
    <div className={`rs-hv${row.ok ? "" : " rs-hv-bad"}`}>
      <div className="rs-hv-main">
        <b>{row.name}</b>
        <span className={`rs-stance rs-${row.prev}`}>{STANCE_LABEL[row.prev]}</span>
        <span className="rs-arrow">→</span>
        <span className={`rs-stance rs-${row.stance}${row.changed ? " rs-changed" : ""}`}>{STANCE_LABEL[row.stance]}</span>
        <span className="rs-hv-flag">{row.changed ? (row.ok ? <span className="rs-ok">✓ 理由</span> : <span className="rs-warn">⚠ 證據不足</span>) : <span className="muted">維持</span>}</span>
        {editable && !edit && <button className="rs-link" onClick={() => setEdit(true)}>改</button>}
      </div>
      {!edit && row.changed && <div className="rs-hv-reason">{row.reason} <span className="muted">證據 {row.evidence.join("、") || "無"}</span></div>}
      {!row.ok && <div className="rs-hv-problem">{row.problem}</div>}
      {edit && (
        <div className="rs-hv-edit">
          <div className="rs-seg">
            {(["overweight", "neutral", "underweight"] as Stance[]).map((s) => (
              <button key={s} className={stance === s ? "on" : ""} onClick={() => setStance(s)}>{STANCE_LABEL[s]}</button>
            ))}
          </div>
          <input value={reason} placeholder="理由（一句）" onChange={(e) => setReason(e.target.value)} />
          <input value={ev} placeholder="證據 ID，用頓號分隔，例如 MC-02、N-11-02" onChange={(e) => setEv(e.target.value)} />
          {err && <div className="rs-hv-problem">{err}</div>}
          <div className="rs-edit-actions">
            <button className="btn-cancel" onClick={() => setEdit(false)}>取消</button>
            <button className="btn-primary" onClick={save}>儲存並重檢</button>
          </div>
        </div>
      )}
    </div>
  );
}

export function HouseViewTab({ report, editable, onSave }: { report: ResearchReport; editable: boolean; onSave: (asset: AssetClass, body: { stance: Stance; reason: string; evidence: string[] }) => Promise<void> }) {
  if (!report.house_view.length) return <div className="rs-empty">AI 起草時會跟上月比較，給 6 類資產加碼／中立／減碼。</div>;
  return (
    <div className="rs-tab">
      <div className="rs-hv-legend muted">上月 → 本月；觀點改變要有理由與 ≥ 2 個證據（R-RS06）</div>
      {report.house_view.map((h) => (
        <HouseRow key={`${h.asset}-${h.stance}-${h.evidence.join()}`} row={h} editable={editable} onSave={onSave} />
      ))}
    </div>
  );
}

const SEV = { high: "高", medium: "中", low: "低" } as const;

function Question({ q, report, editable, onAnswer, onJump }: { q: RsReviewQuestion; report: ResearchReport; editable: boolean; onAnswer: (qid: string, text: string) => Promise<void>; onJump: (sid: string) => void }) {
  const [draft, setDraft] = useState("");
  const [open, setOpen] = useState(false);
  const [saving, setSaving] = useState(false);
  const sec = report.sections.find((s) => s.section_id === q.section_id);
  const submit = async () => {
    setSaving(true);
    try {
      await onAnswer(q.question_id, draft);
      setDraft("");
      setOpen(false);
    } finally {
      setSaving(false);
    }
  };
  return (
    <div className={`rq rq-${q.severity}${q.resolution !== "open" ? " rq-answered" : ""}`}>
      <div className="rq-head">
        <span className={`rs-sev rs-sev-${q.severity}`}>{SEV[q.severity]}</span>
        <button className="rs-link" onClick={() => onJump(q.section_id)}>{sec ? `${sec.no}. ${sec.title}` : q.section_id}</button>
        <span className="rs-q-state">{q.resolution === "open" ? "未處理" : q.resolution === "answered" ? "✓ 已回覆" : "✓ 已改段落"}</span>
      </div>
      <div className="rs-q">{q.question}</div>
      <div className="rs-q-ev muted">證據 {q.evidence.join("、")}</div>
      {q.answer && <div className="rq-answer"><span className="muted">{q.answered_by}：</span>{q.answer}</div>}
      {q.resolution === "open" && editable && !open && (
        <div className="rs-q-actions">
          <button className="btn-primary" onClick={() => setOpen(true)}>回覆</button>
          <button className="btn-secondary" onClick={() => onJump(q.section_id)}>去改段落</button>
        </div>
      )}
      {open && (
        <div className="rq-form">
          <textarea rows={3} value={draft} disabled={saving} placeholder="研究員的說明（AI 不能代答）" onChange={(e) => setDraft(e.target.value)} />
          <div className="rs-edit-actions">
            <button className="btn-cancel" onClick={() => setOpen(false)}>取消</button>
            <button className="btn-primary" disabled={saving || !draft.trim()} onClick={submit}>送出</button>
          </div>
        </div>
      )}
    </div>
  );
}

export function ReviewTab({ report, editable, onAnswer, onJump }: { report: ResearchReport; editable: boolean; onAnswer: (qid: string, text: string) => Promise<void>; onJump: (sid: string) => void }) {
  const qs = report.review_questions;
  if (!qs.length) return <div className="rs-empty">按「AI 審稿」後，審稿員（唯讀、只提問）的問題會一張張出現在這裡。</div>;
  const high = qs.filter((q) => q.severity === "high" && q.resolution === "open").length;
  const order = { high: 0, medium: 1, low: 2 };
  return (
    <div className="rs-tab">
      <div className={`rs-summary ${high ? "bad" : "ok"}`}>{qs.length} 題・{high ? `high 還有 ${high} 題沒處理` : "high 都已處理"}</div>
      {[...qs].sort((a, b) => order[a.severity] - order[b.severity]).map((q) => (
        <Question key={`${q.question_id}-${q.resolution}`} q={q} report={report} editable={editable} onAnswer={onAnswer} onJump={onJump} />
      ))}
      <div className="muted rs-foot">審稿員只讀報告與 facts，不能改稿；回覆只能由研究員填。</div>
    </div>
  );
}

export function CheckTab({ report, onJump }: { report: ResearchReport; onJump: (sid: string) => void }) {
  const c = report.check;
  const [showPass, setShowPass] = useState(false);
  if (!c) return <div className="rs-empty">AI 起草最後會跑規則檢查（R-RS01～R-RS10，純程式）。</div>;
  const fails = c.results.filter((r) => r.status === "fail");
  const passes = c.results.filter((r) => r.status === "pass");
  const history = report.check_history;
  return (
    <div className="rs-tab">
      <div className={`rs-summary ${c.block_count ? "bad" : c.warn_count ? "warn" : "ok"}`}>
        第 {c.round} 輪：BLOCK {c.block_count}・WARN {c.warn_count}
        {history.length > 1 && <span className="muted"> （歷次 {history.map((h) => h.block_count).join(" → ")}）</span>}
      </div>
      {fails.map((r) => (
        <div key={r.rule_id} className={`rs-card rs-card-${r.severity.toLowerCase()}`}>
          <div className="rs-card-head">
            <span className={`sev sev-${r.severity.toLowerCase()}`}>{r.severity}</span>
            <b>{r.rule_id}</b> {r.title}
          </div>
          <div className="rs-card-msg">{r.message}{r.quote && <>：<mark className="rs-mark">{r.quote}</mark></>}</div>
          <div className="rs-card-actions">
            {r.section_id && <button className="rs-link" onClick={() => onJump(r.section_id!)}>看段落</button>}
            <details><summary>看依據</summary>{r.basis}</details>
          </div>
        </div>
      ))}
      {!fails.length && <div className="rs-card rs-card-ok">✓ 10 條規則都通過</div>}
      <button className="rs-link" onClick={() => setShowPass((v) => !v)}>{showPass ? "收起" : `通過的規則（${passes.length}）`}</button>
      {showPass && (
        <ul className="rs-list">
          {passes.map((r) => <li key={r.rule_id}><span className="rs-ok">✓</span> <code>{r.rule_id}</code> {r.title}</li>)}
        </ul>
      )}
    </div>
  );
}
