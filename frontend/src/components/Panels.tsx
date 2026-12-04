// F-42 工作頁元件（白名單，共用）。資料由後端 hydrate，前端不自己算數字。
import { useEffect, useRef, useState } from "react";
import { call } from "../api";
import type { Component, DocItem, Facts, Focus, Form, Light, Panel, Question } from "../types";
import { Code, Dot, Fold, Sheet, Status, Txt, useUi } from "../ui";
import { FactsProvider, useEvidence } from "./Evidence";

export type Send = (event: string, value?: Record<string, unknown>) => Promise<void>;
interface P { c: Component; send: Send; focus: string; live: Live; }
/** 滑桿拖動中的試算結果（放手才寫回案件）。 */
interface Live { amount: number | null; months: number | null; set: (k: "amount" | "months", v: number | null) => void; card: any; facts: Facts | null }

export default function Panels({ panels, send, focus }: { panels: Panel[]; send: Send; focus: Focus | null }) {
  const [amount, setA] = useState<number | null>(null);
  const [months, setM] = useState<number | null>(null);
  const [res, setRes] = useState<{ card: any; facts: Facts } | null>(null);
  const sliders = panels.flatMap((p) => p.components).filter((c) => c.type === "slider");
  const val = (k: string) => sliders.find((c) => c.data.key === k)?.data.value;
  const code = panels.flatMap((p) => p.components).find((c) => c.type === "calc_card")?.data.code;
  const seq = useRef(0);
  useEffect(() => {
    if ((amount === null && months === null) || !code) return;
    const id = ++seq.current;
    const t = setTimeout(() => call<{ card: any; facts: Facts }>(`/customer/estimate?code=${code}&amount=${amount ?? val("amount")}&months=${months ?? val("months")}`)
      .then((r) => { if (id === seq.current) setRes(r); }).catch(() => {}), 60);
    return () => clearTimeout(t);
    // eslint-disable-next-line
  }, [amount, months, code]);
  const live: Live = { amount, months, set: (k, v) => { (k === "amount" ? setA : setM)(v); if (v === null) { seq.current++; setRes(null); } }, card: res?.card ?? null, facts: res?.facts ?? null };
  return (
    <div className="panels">
      {panels.map((p) => <PanelView key={p.panel_id} p={p} send={send} focus={focus?.panel === p.panel_id ? focus : null} live={live} />)}
    </div>
  );
}

function PanelView({ p, send, focus, live }: { p: Panel; send: Send; focus: Focus | null; live: Live }) {
  const ref = useRef<HTMLElement>(null);
  useEffect(() => {
    if (!focus) return;
    const t = setTimeout(() => {
      const el = ref.current?.querySelector<HTMLElement>(`[data-f="${focus.field}"]`) ?? ref.current;
      el?.scrollIntoView({ behavior: "smooth", block: "center" });
    }, 80);
    return () => clearTimeout(t);
  }, [focus]);
  return (
    <section ref={ref} className={p.open ? "panel open" : "panel"}>
      <button className="panel-h" aria-expanded={p.open} onClick={() => send("toggle", { panel: p.panel_id })}><i aria-hidden="true">{p.open ? "▾" : "▸"}</i>{p.title}</button>
      {p.open && <div className="panel-b">{p.components.map((c) => {
        const V = VIEWS[c.type];
        return V ? <V key={c.id} c={c} send={send} focus={focus?.component === c.id ? focus.field : ""} live={live} /> : null;
      })}</div>}
    </section>
  );
}

const hl = (focus: string, k: string) => (focus === k ? " hl" : "");

// ---------- form ----------
interface Field { key: string; label: string; kind: "choice" | "select" | "number"; value: any; src: "ai" | "user" | "empty"; options?: { label: string; value: any }[]; scale?: number }
function FormView({ c, send, focus }: P) {
  const d = c.data as { fields: Field[]; locked: boolean; confirmed: boolean; ready: boolean };
  return (
    <>
      {d.fields.map((f) => <FieldRow key={f.key} f={f} locked={d.locked} send={send} focus={focus} />)}
      {!d.locked && !d.confirmed && <div className="row end"><button className="btn primary" disabled={!d.ready} onClick={() => send("confirm_form")}>確認</button></div>}
    </>
  );
}
function FieldRow({ f, locked, send, focus }: { f: Field; locked: boolean; send: Send; focus: string }) {
  const set = (value: unknown) => send("field", { key: f.key, value });
  const shown = f.value == null ? "" : String(f.value / (f.scale ?? 1));
  const [t, setT] = useState(shown);
  useEffect(() => { if (f.kind === "number") setT(shown); /* eslint-disable-next-line */ }, [shown]);
  return (
    <div className={`field ${f.src}${hl(focus, f.key)}`} data-f={f.key}>
      <label htmlFor={`f-${f.key}`}>{f.label}</label>
      {f.kind === "choice" && <div className="chips" id={`f-${f.key}`}>{f.options!.map((o) => (
        <button key={o.label} type="button" disabled={locked} aria-pressed={o.value === f.value} className={o.value === f.value ? "chip on" : "chip"} onClick={() => set(o.value)}>{o.label}</button>))}</div>}
      {f.kind === "select" && <select id={`f-${f.key}`} disabled={locked} value={f.value ?? ""} onChange={(e) => set(e.target.value)}>
        {!f.options!.some((o) => o.value === f.value) && <option value={f.value ?? ""}>{f.value ?? ""}</option>}
        {f.options!.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}</select>}
      {f.kind === "number" && <input id={`f-${f.key}`} type="number" min={0} disabled={locked} value={t} onChange={(e) => setT(e.target.value)}
        onBlur={() => { if (t !== "" && t !== shown) set(Math.round(Number(t) * (f.scale ?? 1))); }} onKeyDown={(e) => { if (e.key === "Enter") e.currentTarget.blur(); }} />}
    </div>
  );
}

// ---------- slider ----------
function SliderView({ c, send, focus, live }: P) {
  const d = c.data as { key: "amount" | "months"; label: string; min: number; max: number; step: number; value: number; unit: string; scale: number; marks: { value: number; text: string }[]; locked: boolean };
  const v = live[d.key] ?? d.value;
  const pct = (x: number) => ((x - d.min) / (d.max - d.min)) * 100;
  const commit = () => { const x = live[d.key]; if (x !== null && x !== d.value) send("terms", { [d.key]: x }).finally(() => live.set(d.key, null)); else live.set(d.key, null); };
  return (
    <div className={`slider${hl(focus, d.key)}`} data-f={d.key}>
      <div className="row"><label htmlFor={`s-${d.key}`}>{d.label}</label><span className="grow" /><b>{(v / d.scale).toLocaleString("zh-TW")} {d.unit}</b></div>
      <input id={`s-${d.key}`} type="range" min={d.min} max={d.max} step={d.step} value={v} disabled={d.locked} style={{ "--p": `${pct(v)}%` } as React.CSSProperties}
        onChange={(e) => live.set(d.key, +e.target.value)} onPointerUp={commit} onKeyUp={commit} onBlur={commit} />
      {d.marks.map((m) => <div key={m.value} className="tk" style={{ left: `${pct(m.value)}%` }}><Txt t={m.text} /></div>)}
    </div>
  );
}

// ---------- calc_card ----------
function CalcView({ c, send, focus, live }: P) {
  const d = c.data;
  const rows = ((live.card ?? d).rows) as [string, string][];
  const body = <dl className="nums big">{rows.map(([k, v]) => <div key={k}><dt>{k}</dt><dd><Txt t={v} /></dd></div>)}</dl>;
  return (
    <div className={`calc${hl(focus, "fee")}`} data-f="fee">
      <div className="row"><b>{d.name}</b><Code c={d.code} /></div>
      {live.card && live.facts ? <FactsProvider value={live.facts}>{body}</FactsProvider> : body}
      {d.next && <div className="row end"><button className="btn primary" onClick={() => send("next_docs")}>下一步</button></div>}
    </div>
  );
}

// ---------- product_cards ----------
interface Card { code: string; name: string; summary: string; nums: [string, string][]; conditions: string[]; why: string[]; selected: boolean }
function CardsView({ c, send }: P) {
  const d = c.data as { cards: Card[]; locked: boolean };
  return <>{d.cards.map((p) => (
    <article key={p.code} className={p.selected ? "card sel" : "card"}>
      <div className="row"><h3>{p.name}</h3><Code c={p.code} /></div>
      <p><Txt t={p.summary} /></p>
      <dl className="nums">{p.nums.map(([k, v]) => <div key={k}><dt>{k}</dt><dd><Txt t={v} /></dd></div>)}</dl>
      <div className="row"><span className="cond">{p.conditions.map((x) => <i key={x}>{x}</i>)}</span>
        {p.selected ? <b className="ok">已選</b> : !d.locked && <button className="btn primary" onClick={() => send("select", { code: p.code })}>選這個</button>}</div>
      <Fold label="為什麼適合你"><ul>{p.why.map((w) => <li key={w}><Txt t={w} /></li>)}</ul></Fold>
    </article>))}</>;
}

// ---------- checklist ----------
function ChecklistView({ c, send, focus }: P) {
  const ui = useUi();
  const ev = useEvidence();
  const d = c.data as { items: DocItem[]; received: number; total: number; editable: boolean; fresh: boolean; groups: string[] };
  return (
    <>
      <div className="row sum"><b className="count">{d.received}<small>／{d.total}</small></b><span className="meter"><i style={{ width: `${(d.received / d.total) * 100}%` }} /></span>
        {d.editable && d.fresh && <button className="btn primary" onClick={() => send("load")}>載入我的檔案</button>}</div>
      {d.groups.map((g) => {
        const list = d.items.filter((i) => i.group === g);
        return list.length > 0 && <Fold key={g} open label={<>{g}<em>{list.filter((i) => i.status === "received").length}／{list.length}</em></>}>
          {list.map((i) => (
            <div key={i.code} className={`doc${hl(focus, i.code)}`} data-f={i.code}>
              {i.prefill && i.status === "missing" ? <span className="st filled">已填</span> : <Status s={i.status} />}
              <div className="grow"><b>{i.plain_name}</b> <Code c={i.code} />
                {i.file && !i.form ? <div><button className="link sm" onClick={() => ev.openDoc(i.source, i.plain_name)}>{i.file}</button></div> : null}
                {i.status === "expired" ? <div className="sub">{i.todo}</div> : i.status === "missing" && !i.prefill ? <div className="sub">{i.where}</div> : null}</div>
              {i.form && <button className="btn sm" onClick={() => ui.openForm(i.code)}>看表單</button>}
              {d.editable && i.status !== "received" && <button className="btn sm primary" onClick={() => send("load", { code: i.code })}>{i.prefill ? "確認" : "載入"}</button>}
            </div>))}
        </Fold>;
      })}
    </>
  );
}

// ---------- health_lights ----------
interface Health {
  consent: boolean; can_check: boolean; missing: number; submitted: boolean; year: number; flow_light: Light; flows: { label: string; value: number; text: string; code: string | null }[];
  lights: { key: string; label: string; light: Light; reasons: string[] }[]; issues: { key: string; light: Light; title: string; advice: string; why: string }[];
}
function HealthView({ c, send, focus }: P) {
  const d = c.data as Health;
  if (!d.consent) return <div className={`center-btn${hl(focus, "consent")}`} data-f="consent"><button className="btn primary lg" disabled={!d.can_check} onClick={() => send("consent")}>同意查詢聯徵並開始體檢</button></div>;
  const max = Math.max(...d.flows.map((f) => f.value));
  return (
    <>
      <div className="card">
        <h3><Dot l={d.flow_light} /> {d.year} 年三個數字對不對得起來</h3>
        {d.flows.map((f) => <div key={f.label} className="flow"><span>{f.label}{f.code && <> <Code c={f.code} /></>}</span><div><i style={{ width: `${(f.value / max) * 100}%` }} /></div><b><Txt t={f.text} /></b></div>)}
      </div>
      <div className="lights">{d.lights.map((l) => <div key={l.key} className="light"><div className="row"><Dot l={l.light} /><b>{l.label}</b></div><Fold><ul>{l.reasons.map((r) => <li key={r}><Txt t={r} /></li>)}</ul></Fold></div>)}</div>
      <div data-f="issues" className={`issues${hl(focus, "issues")}`}>{d.issues.map((i) => (
        <div key={i.key} className={`issue ${i.light}`}><Dot l={i.light} /><div className="grow"><b>{i.title}</b><div><Txt t={i.advice} /></div><Fold><Txt t={i.why} /></Fold></div>
          {i.key === "cap" && !d.submitted && <button className="btn sm" onClick={() => send("open", { panel: "terms" })}>調整金額</button>}</div>))}</div>
      {!d.submitted && <div className="row end">{d.missing ? <button className="btn" onClick={() => send("open", { panel: "docs" })}>還缺 {d.missing} 份文件</button>
        : <button className="btn primary lg" onClick={() => send("submit")}>送出申請</button>}</div>}
    </>
  );
}

// ---------- question_answer ----------
function QaView({ c, send }: P) {
  const d = c.data as { questions: Question[]; locked: boolean };
  return <>{d.questions.map((q, i) => <Qa key={q.key} q={q} no={i + 1} locked={d.locked} send={send} />)}</>;
}
function Qa({ q, no, locked, send }: { q: Question; no: number; locked: boolean; send: Send }) {
  const [edit, setEdit] = useState(false);
  const [v, set] = useState("");
  const open = !q.answer || edit;
  const go = async (text: string) => { await send("qa", { key: q.key, text }); setEdit(false); set(""); };
  return (
    <div className={q.answer ? "qa done" : "qa"}>
      <span className="tick">{q.answer ? "✓" : no}</span>
      <div className="grow"><b><Txt t={q.question} /></b>
        {!open ? <div className="row"><span className="grow">{q.answer}</span>{!locked && <button className="link sm" onClick={() => { setEdit(true); set(q.answer); }}>修改</button>}</div> : <>
          <div className="chips">{q.choices.map((x) => <button key={x} className="chip" onClick={() => go(x)}>{x}</button>)}</div>
          <div className="row"><input className="grow" value={v} maxLength={300} aria-label="自己回答" onChange={(e) => set(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter" && !e.nativeEvent.isComposing && v.trim()) go(v); }} />
            <button className="btn sm primary" disabled={!v.trim()} onClick={() => go(v)}>回答</button></div></>}
      </div>
    </div>
  );
}

// ---------- doc_preview ----------
function PreviewView({ c, send }: P) {
  const d = c.data as { code: string; form: Form; needed: boolean; done: boolean; editable: boolean };
  const ui = useUi();
  return (
    <>
      <div className="mini"><Sheet f={d.form} /></div>
      <div className="row end"><button className="btn" onClick={() => ui.openForm(d.code)}>放大</button>
        {d.needed && (d.done ? <b className="ok">已確認</b> : d.editable && <button className="btn primary" onClick={() => send("load", { code: d.code })}>確認</button>)}</div>
    </>
  );
}

const VIEWS: Record<string, (p: P) => React.ReactNode> = {
  form: FormView, slider: SliderView, calc_card: CalcView, product_cards: CardsView, checklist: ChecklistView, health_lights: HealthView, question_answer: QaView, doc_preview: PreviewView,
};
