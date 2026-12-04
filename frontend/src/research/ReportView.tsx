// 中欄：月報本體（README 17.5、17.6）。事實區與研究員觀點區用不同底色（鐵律 25）。
// 第五份（F-370～F-373）：頁首大標＋副標一行、不放 AI 說明框（封面段落裡的 AI 聲明句照留）；出處代碼與「沒有出處」不顯示，
// 滑過（桌機）或點（手機）有出處的句子跳出出處卡（中文名稱＋數值＋日期，用既有 facts 組，不呼叫模型）；
// 每段一顆「編輯」（研究員觀點可改、事實唯讀；取消／請 AI 重寫／儲存）；不顯示規則代碼、檔案路徑；文字經 displayText。
import { useEffect, useRef, useState } from "react";
import { displayName, displayText } from "../lib/displayText";
import { Chart } from "./charts";
import type { Edition, ResearchReport, RsSection } from "./types";

/** 觀點區、聲明裡的 [ID] 引用不顯示（出處 ID 只留在資料結構裡） */
const stripIds = (t: string) => t.replace(/\[(?:[A-Z]{1,3}-[\w.-]+(?:[、,，\s]+)?)+\]/g, "").replace(/\s+([。，！？；])/g, "$1");

type SrcRow = { k: string; name: string; val: string; date: string };

/** 一句話引用的出處 → 出處卡的列（找不到的 ID 不列；全部找不到 → 這句不做滑過效果） */
function sourceRows(ids: string[], report: ResearchReport): SrcRow[] {
  return ids
    .map((id) => {
      const fact = report.facts[id];
      if (fact) return { k: id, name: displayName(fact.label), val: fact.display, date: fact.as_of ? `資料基準日 ${fact.as_of}` : "" };
      const news = report.news.find((n) => n.news_id === id);
      if (news) return { k: id, name: displayText(news.title), val: displayText(news.source_label), date: news.date };
      const macro = report.macro.find((m) => m.indicator_id === id);
      if (macro) return { k: id, name: displayText(macro.name), val: `${macro.latest}${macro.unit}`, date: `公布 ${macro.released_on}` };
      return null;
    })
    .filter((x): x is SrcRow => !!x);
}

/** 出處卡：每個出處一列（中文名稱＋數值＋日期） */
function SourceCard({ rows }: { rows: SrcRow[] }) {
  return (
    <span className="rs-pop" role="tooltip">
      <b className="rs-pop-h">出處</b>
      {rows.map((r) => (
        <span key={r.k} className="rs-pop-row">
          <span>{r.name}</span>
          <span className="rs-pop-big">{[r.val, r.date].filter(Boolean).join("・")}</span>
        </span>
      ))}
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
  const [mode, setMode] = useState<"" | "edit">("");
  const [tip, setTip] = useState(-1);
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
          {s.key !== "appendix" && s.key !== "cover" ? `${s.no}. ` : ""}{displayText(s.title)}
          {s.advisor_only && <span className="rs-tag">只在理專版</span>}
          {s.updated_by === "researcher" && <span className="rs-tag rs-tag-human">研究員改過</span>}
        </h3>
        {editable && mode !== "edit" && (
          <span className="rs-sec-actions">
            <button className="btn-secondary" disabled={busy} onClick={() => { setDraft(s.view); setMode("edit"); }}>編輯</button>
          </span>
        )}
      </header>
      {s.table && (
        <details className="rs-sec-table" open={s.key !== "market_review"}>
          <summary>表格（程式計算）</summary>
          <table className="rs-table">
            <thead><tr>{s.table.columns.map((c) => <th key={c}>{c}</th>)}</tr></thead>
            <tbody>{s.table.rows.map((r, i) => <tr key={i}>{r.map((c, j) => <td key={j}>{c}</td>)}</tr>)}</tbody>
          </table>
          <div className="rs-chart-src">資料：{/[/\\]|\.json/.test(s.table.source) ? "本行月報酬資料" : displayText(s.table.source)}</div>
        </details>
      )}
      {charts.length > 0 && <div className="rs-charts">{charts.map((c) => <Chart key={c.chart_id} spec={c} />)}</div>}
      {s.facts.length > 0 && (
        <div className={`rs-block rs-fact${mode === "edit" ? " rs-readonly" : ""}`}>
          <span className="rs-block-label">{mode === "edit" ? "事實（程式產生，不能改數字）" : "事實"}</span>
          <ul>
            {s.facts.map((f, i) => {
              const rows = sourceRows(f.sources, report);
              const has = rows.length > 0;
              return (
                <li key={i} className={has ? `rs-has-src${tip === i ? " on" : ""}` : ""} tabIndex={has ? 0 : undefined}
                  onClick={has ? () => setTip(tip === i ? -1 : i) : undefined} onBlur={() => setTip(-1)}>
                  {displayText(f.text)}
                  {has && <SourceCard rows={rows} />}
                </li>
              );
            })}
          </ul>
        </div>
      )}
      {(s.view || mode === "edit") && (
        <div className="rs-block rs-view">
          <span className="rs-block-label">{s.key === "talking_points" ? "面談重點" : s.key === "appendix" ? "聲明" : "研究員觀點"}</span>
          {mode === "edit" ? (
            <div className="rs-edit">
              <textarea rows={Math.max(3, draft.split("\n").length + 1)} value={draft} disabled={saving || busy} onChange={(e) => setDraft(e.target.value)} />
              <div className="rs-edit-actions">
                <span className="g-grow" />
                <button className="btn-cancel" disabled={saving} onClick={() => { setDraft(s.view); setMode(""); }}>取消</button>
                <button className="btn-secondary" disabled={saving || busy}
                  onClick={() => { onRewrite(draft !== s.view ? `參考研究員修改後的文字重寫：${draft}` : "更精簡"); setMode(""); }}>請 AI 重寫</button>
                <button className="btn-primary" disabled={saving || draft === s.view} onClick={save}>{saving ? "儲存中…" : "儲存"}</button>
              </div>
            </div>
          ) : (
            <p><Marked text={displayText(stripIds(s.view))} quotes={quotes} /></p>
          )}
        </div>
      )}
      {blocks.length > 0 && <div className="rs-sec-problem">⚠ {blocks.map((p) => p.message).join("；")}</div>}
    </section>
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
          <h2>{displayText(report.title)}</h2>
          <div className="rs-cover-sub">
            {[edition === "client" ? "客戶版" : "理專版", `資料基準日 ${report.as_of}`, displayName(report.author), report.status_label].filter(Boolean).join("・")}
          </div>
        </div>
      </div>
      {edition === "client" && cv && (
        <div className={`rs-cv-note${cv.compliance_status === "signed" ? " ok" : ""}`}>
          {cv.compliance_status === "none" && "法遵未送出"}
          {cv.compliance_status === "reviewing" && "法遵審查中"}
          {cv.compliance_status === "signed" && `法遵已核決：${cv.conclusion_label}${cv.revised ? "，已換成法遵修訂稿" : ""}`}
        </div>
      )}
      {list.map((s) => (
        <Section key={`${edition}-${s.section_id}`} s={s} report={report} busy={busy} focused={focus === s.section_id}
          editable={editable && edition === "advisor" && s.key !== "cover" && s.key !== "appendix"}
          onSaveView={(t) => onSaveView(s.section_id, t)} onRewrite={(t) => onRewrite(s.section_id, t)} />
      ))}
      {edition === "client" && cv && cv.disclaimers.length > 0 && (
        <div className="rs-disclaimers">{cv.disclaimers.map((d) => <p key={d}>{displayText(d)}</p>)}</div>
      )}
    </article>
  );
}
