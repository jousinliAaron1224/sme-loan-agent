// 中欄：月報本體（README 17.5、17.6）。事實區與研究員觀點區用不同底色（鐵律 25）；出處 ID 滑過看內容與算法。
import { useEffect, useRef, useState } from "react";
import { Chart } from "./charts";
import type { Edition, ResearchReport, RsSection } from "./types";

function SourceChip({ id, report }: { id: string; report: ResearchReport }) {
  const fact = report.facts[id];
  const news = report.news.find((n) => n.news_id === id);
  const macro = report.macro.find((m) => m.indicator_id === id);
  const known = !!(fact || news || macro);
  return (
    <span className={`rs-src${known ? "" : " rs-src-bad"}`} tabIndex={0}>
      {id}
      <span className="rs-pop" role="tooltip">
        {fact && (
          <>
            <b>{fact.label}</b>
            <span className="rs-pop-big">{fact.display}</span>
            <span>算法：{fact.method}</span>
            <span className="muted">{fact.source}・{fact.as_of}</span>
          </>
        )}
        {!fact && news && (
          <>
            <b>{news.title}</b>
            <span>{news.body}</span>
            <span className="muted">{news.source_label}・{news.date}（虛構）</span>
          </>
        )}
        {!fact && !news && macro && (
          <>
            <b>{macro.name}</b>
            <span className="rs-pop-big">{macro.latest}{macro.unit}</span>
            <span>前值 {macro.previous}{macro.unit}・公布 {macro.released_on}</span>
          </>
        )}
        {!known && <span>找不到這個出處 ID</span>}
      </span>
    </span>
  );
}

/** 觀點文字裡被規則抓到的片段標紅 */
function Marked({ text, quotes }: { text: string; quotes: string[] }) {
  const q = quotes.find((x) => x && text.includes(x));
  if (!q) return <>{text}</>;
  const i = text.indexOf(q);
  return (
    <>
      {text.slice(0, i)}
      <mark className="rs-mark">{q}</mark>
      {text.slice(i + q.length)}
    </>
  );
}

function Section({ s, report, editable, busy, focused, onSaveView, onRewrite }: {
  s: RsSection;
  report: ResearchReport;
  editable: boolean;
  busy: boolean;
  focused: boolean;
  onSaveView: (text: string) => Promise<void>;
  onRewrite: (instruction: string) => void;
}) {
  const [mode, setMode] = useState<"" | "edit" | "rewrite">("");
  const [draft, setDraft] = useState(s.view);
  const [saving, setSaving] = useState(false);
  const ref = useRef<HTMLElement>(null);
  useEffect(() => {
    if (focused) ref.current?.scrollIntoView({ behavior: "smooth", block: "start" });
  }, [focused]);
  useEffect(() => {
    setDraft(s.view);
  }, [s.view]);
  const blocks = s.problems.filter((p) => p.severity === "BLOCK");
  const charts = s.chart_ids.map((id) => report.charts.find((c) => c.chart_id === id)).filter((c) => !!c);
  const quotes = s.problems.map((p) => p.quote ?? "");
  const save = async () => {
    setSaving(true);
    try {
      await onSaveView(draft);
      setMode("");
    } finally {
      setSaving(false);
    }
  };
  return (
    <section ref={ref} className={`rs-sec${focused ? " rs-sec-focus" : ""}${blocks.length ? " rs-sec-block" : ""}`} id={`rs-sec-${s.section_id}`}>
      <header className="rs-sec-head">
        <h3>
          {s.key !== "appendix" && s.key !== "cover" ? `${s.no}. ` : ""}{s.title}
          {s.advisor_only && <span className="rs-tag">只在理專版</span>}
          {s.updated_by === "researcher" && <span className="rs-tag rs-tag-human">研究員改過</span>}
          {blocks.map((p) => <span key={p.rule_id} className="sev sev-block" title={p.message}>{p.rule_id}</span>)}
        </h3>
        {editable && (
          <span className="rs-sec-actions">
            <button className="btn-secondary" disabled={busy} onClick={() => setMode(mode === "rewrite" ? "" : "rewrite")}>重寫這段</button>
            <button className="btn-secondary" disabled={busy} onClick={() => setMode(mode === "edit" ? "" : "edit")}>改觀點</button>
          </span>
        )}
      </header>
      {mode === "rewrite" && <RewriteBox busy={busy} onGo={(t) => { onRewrite(t); setMode(""); }} onCancel={() => setMode("")} />}
      {s.table && (
        <details className="rs-sec-table" open={s.key !== "market_review"}>
          <summary>表格（程式計算）</summary>
          <table className="rs-table">
            <thead><tr>{s.table.columns.map((c) => <th key={c}>{c}</th>)}</tr></thead>
            <tbody>{s.table.rows.map((r, i) => <tr key={i}>{r.map((c, j) => <td key={j}>{c}</td>)}</tr>)}</tbody>
          </table>
          <div className="rs-chart-src">資料：{s.table.source}</div>
        </details>
      )}
      {charts.length > 0 && <div className="rs-charts">{charts.map((c) => <Chart key={c.chart_id} spec={c} />)}</div>}
      {s.facts.length > 0 && (
        <div className="rs-block rs-fact">
          <span className="rs-block-label">事實</span>
          <ul>
            {s.facts.map((f, i) => (
              <li key={i} className={f.sources.length ? "" : "rs-nosrc"}>
                {f.text} {f.sources.map((id) => <SourceChip key={id} id={id} report={report} />)}
                {!f.sources.length && <span className="sev sev-block">沒有出處</span>}
              </li>
            ))}
          </ul>
        </div>
      )}
      {(s.view || mode === "edit") && (
        <div className="rs-block rs-view">
          <span className="rs-block-label">{s.key === "talking_points" ? "面談重點" : s.key === "appendix" ? "聲明" : "研究員觀點"}</span>
          {mode === "edit" ? (
            <div className="rs-edit">
              <textarea rows={Math.max(3, draft.split("\n").length + 1)} value={draft} disabled={saving} onChange={(e) => setDraft(e.target.value)} />
              <div className="rs-edit-actions">
                <span className="muted">觀點區不能出現新數字、不預測價位（R-RS04、R-RS09）</span>
                <button className="btn-cancel" disabled={saving} onClick={() => { setDraft(s.view); setMode(""); }}>取消</button>
                <button className="btn-primary" disabled={saving || draft === s.view} onClick={save}>{saving ? "儲存中…" : "儲存並重檢"}</button>
              </div>
            </div>
          ) : (
            <p><Marked text={s.view} quotes={quotes} /></p>
          )}
        </div>
      )}
      {blocks.length > 0 && <div className="rs-sec-problem">⚠ {blocks.map((p) => p.message).join("；")}</div>}
    </section>
  );
}

function RewriteBox({ busy, onGo, onCancel }: { busy: boolean; onGo: (t: string) => void; onCancel: () => void }) {
  const [t, setT] = useState("");
  const chips = ["語氣更保守", "更精簡", "補上出處"];
  return (
    <div className="rs-rewrite">
      <span className="muted">要 AI 怎麼改？</span>
      {chips.map((c) => <button key={c} className="rs-chip" disabled={busy} onClick={() => onGo(c)}>{c}</button>)}
      <input value={t} placeholder="或自己寫一句" onChange={(e) => setT(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter" && t.trim()) onGo(t.trim()); }} />
      <button className="btn-primary" disabled={busy || !t.trim()} onClick={() => onGo(t.trim())}>重寫</button>
      <button className="btn-cancel" onClick={onCancel}>取消</button>
    </div>
  );
}

export function ReportView({ report, edition, editable, busy, focus, onSaveView, onRewrite }: {
  report: ResearchReport;
  edition: Edition;
  editable: boolean;
  busy: boolean;
  focus: string;
  onSaveView: (sectionId: string, text: string) => Promise<void>;
  onRewrite: (sectionId: string, instruction: string) => void;
}) {
  const cv = report.client_version;
  const list = edition === "client" ? cv?.sections ?? [] : report.sections;
  return (
    <article className={`rs-doc${edition === "client" ? " rs-doc-client" : ""}`}>
      <div className="rs-cover">
        <div>
          <div className="rs-cover-id">{report.report_id}・{edition === "client" ? "客戶版" : "理專版（內部）"}</div>
          <h2>{report.title}</h2>
          <div className="muted">資料基準日 {report.as_of}・作者 {report.author}・{report.status_label}</div>
        </div>
        <div className="rs-ai-note">{report.ai_disclaimer}</div>
      </div>
      {edition === "client" && cv && (
        <div className={`rs-cv-note${cv.compliance_status === "signed" ? " ok" : ""}`}>
          {cv.compliance_status === "none" && "客戶版還沒送法遵"}
          {cv.compliance_status === "reviewing" && `法遵審查中（${cv.compliance_case_id}）`}
          {cv.compliance_status === "signed" && `法遵已核決：${cv.conclusion_label}（${cv.compliance_case_id}）${cv.revised ? "，已換成法遵修訂稿" : ""}`}
        </div>
      )}
      {list.map((s) => (
        <Section key={`${edition}-${s.section_id}`} s={s} report={report} busy={busy} focused={focus === s.section_id}
          editable={editable && edition === "advisor" && s.key !== "cover" && s.key !== "appendix"}
          onSaveView={(t) => onSaveView(s.section_id, t)} onRewrite={(t) => onRewrite(s.section_id, t)} />
      ))}
      {edition === "client" && cv && cv.disclaimers.length > 0 && (
        <div className="rs-disclaimers">{cv.disclaimers.map((d) => <p key={d}>{d}</p>)}</div>
      )}
    </article>
  );
}
