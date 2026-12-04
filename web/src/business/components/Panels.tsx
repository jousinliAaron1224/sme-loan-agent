// 照抄自組員客戶端 repo（AI 金融夥伴）frontend/src/components/Panels.tsx，來源 commit 7b59d45；改動見 web/src/business/CustomerApp.tsx 檔頭。
// F-42 工作頁元件（白名單，共用）。資料由後端 hydrate，前端不自己算數字。
import { useEffect, useRef, useState } from "react";
import { LoanCashflow, type LoanComparison } from "../../personal/LoanCashflow";
import { call, PERSONAL_LOAN_PATH } from "../api";
import type { Component, DocItem, Facts, Focus, Form, Light, Panel, Question, Step } from "../types";
import { Code, Fold, Lamp, noGloss, Sheet, Status, Txt, useUi } from "../ui";
import { FactsProvider, useEvidence } from "./Evidence";
import { displayName, displayText } from "../../lib/displayText";
import { BaForm, Booking, UboTable } from "../modules/biz-account/BizAccount";
import { PayFile, RosterTable } from "../modules/payroll/Payroll";
import { LcCheck } from "../modules/trade-lc/TradeLc";

export type Send = (event: string, value?: Record<string, unknown>) => Promise<void>;
interface P { c: Component; send: Send; focus: string; live: Live; }
/** 滑桿拖動中的試算結果（放手才寫回案件）。 */
interface Live { amount: number | null; months: number | null; set: (k: "amount" | "months", v: number | null) => void; card: any; facts: Facts | null }

export default function Panels({ steps, panels, send, focus }: { steps: Step[]; panels: Panel[]; send: Send; focus: Focus | null }) {
  const [amount, setA] = useState<number | null>(null);
  const [months, setM] = useState<number | null>(null);
  const [res, setRes] = useState<{ card: any; facts: Facts } | null>(null);
  const all = [...steps, ...panels].flatMap((p) => p.components);
  const sliders = all.filter((c) => c.type === "slider");
  const val = (k: string) => sliders.find((c) => c.data.key === k)?.data.value;
  const code = all.find((c) => c.type === "calc_card")?.data.code;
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
      {steps.length > 0 && <ol className="steps">{steps.map((p) => <StepView key={p.panel_id} p={p} send={send} focus={focus?.panel === p.panel_id ? focus : null} live={live} />)}</ol>}
      {panels.map((p) => <PanelView key={p.panel_id} p={p} send={send} focus={focus?.panel === p.panel_id ? focus : null} live={live} />)}
    </div>
  );
}

function useFocusScroll(focus: Focus | null) {
  const ref = useRef<any>(null);
  useEffect(() => {
    if (!focus) return;
    const t = setTimeout(() => {
      const el = (focus.field && ref.current?.querySelector(`[data-f="${focus.field}"]`)) || ref.current;
      el?.scrollIntoView({ behavior: "smooth", block: focus.field ? "center" : "start" });
    }, 80);
    return () => clearTimeout(t);
  }, [focus]);
  return ref;
}

const list = (p: { components: Component[] }, send: Send, focus: Focus | null, live: Live) => p.components.map((c) => {
  const V = VIEWS[c.type];
  return V ? <V key={c.id} c={c} send={send} focus={focus?.component === c.id ? focus.field : ""} live={live} /> : null;
});

/** 步驟：目前（展開）／已完成（收合，可點開修改）／需重新確認／未開始（鎖定）。 */
function StepView({ p, send, focus, live }: { p: Step; send: Send; focus: Focus | null; live: Live }) {
  const ref = useFocusScroll(focus);
  useEffect(() => {
    if (!p.open) return;
    const t = setTimeout(() => ref.current?.scrollIntoView({ behavior: "smooth", block: "start" }), 60);
    return () => clearTimeout(t);
    // eslint-disable-next-line
  }, [p.open]);
  const go = () => { if (p.can_open && !p.open) send("goto", { step: p.panel_id }); };
  return (
    <li ref={ref} className={`step ${p.status}`} aria-current={p.open ? "step" : undefined}>
      <div className="step-h" onClick={go}>
        <span className="no">{p.status === "done" ? "✓" : p.no}</span>
        <button type="button" disabled={!p.can_open || p.open} onClick={(e) => { e.stopPropagation(); go(); }}>{p.title}</button>
        {p.summary && <span className="sum">｜<Txt t={p.summary} /></span>}
        {p.status === "stale" && <span className="re">需重新確認</span>}
      </div>
      {p.open && <div className="panel-b">{list(p, send, focus, live)}
        <div className="row nav">{p.can_back && <button className="btn" onClick={() => send("back")}>回上一步</button>}<span className="grow" />
          {p.final || p.panel_id === "submit" ? <button className="btn primary lg" disabled={!!p.final && !p.can_next} onClick={() => send(p.final_event ?? "submit")}>{p.final_label ?? "送出申請"}</button>
            : <button className="btn primary lg" disabled={!p.can_next} onClick={() => send("next")}>下一步</button>}</div></div>}
    </li>
  );
}

function PanelView({ p, send, focus, live }: { p: Panel; send: Send; focus: Focus | null; live: Live }) {
  const ref = useFocusScroll(focus);
  return (
    <section ref={ref} className={p.open ? "panel open" : "panel"}>
      <button className="panel-h" aria-expanded={p.open} onClick={() => send("toggle", { panel: p.panel_id })}><i aria-hidden="true">{p.open ? "▾" : "▸"}</i>{p.title}</button>
      {p.open && <div className="panel-b">{list(p, send, focus, live)}</div>}
    </section>
  );
}

const hl = (focus: string, k: string) => (focus === k ? " hl" : "");

// ---------- form ----------
interface Field { key: string; label: string; kind: "choice" | "select" | "number" | "text"; value: any; src: "ai" | "user" | "empty"; options?: { label: string; value: any }[]; scale?: number; unit?: string; numeric?: boolean; clearable?: boolean; note?: string | null }
function FormView({ c, send, focus }: P) {
  const d = c.data as { fields: Field[]; locked: boolean };
  return (
    <>
      {d.fields.map((f) => <FieldRow key={f.key} f={f} locked={d.locked} send={send} focus={focus} />)}
    </>
  );
}
function FieldRow({ f, locked, send, focus }: { f: Field; locked: boolean; send: Send; focus: string }) {
  const set = (value: unknown) => send("field", { key: f.key, value });
  const shown = f.value == null ? "" : f.kind === "number" ? String(f.value / (f.scale ?? 1)) : String(f.value);
  const [t, setT] = useState(shown);
  useEffect(() => { setT(shown); }, [shown]);
  const [other, setOther] = useState(false);
  const [note, setNote] = useState(f.note ?? "");
  useEffect(() => { setNote(f.note ?? ""); if (f.value === "other" || (f.value != null && f.value !== "")) setOther(f.value === "other"); }, [f.note, f.value]);
  return (
    <div className={`field ${f.src}${hl(focus, f.key)}`} data-f={f.key}>
      <label htmlFor={`f-${f.key}`}>{f.label}</label>
      {f.kind === "choice" && <div className="chips" id={`f-${f.key}`}>{f.options!.map((o) => (
        <button key={o.label} type="button" disabled={locked} aria-pressed={o.value === f.value} className={o.value === f.value ? "chip on" : "chip"} onClick={() => set(o.value)}>{o.label}</button>))}</div>}
      {f.kind === "select" && <select id={`f-${f.key}`} disabled={locked} value={other ? "other" : f.value ?? ""}
        onChange={(e) => { const v = e.target.value; if (v === "other" && f.key === "purpose") { setOther(true); return; } setOther(false); set(f.numeric ? Number(v) : v); }}>
        {(f.value == null || f.value === "") && !other ? <option value="" disabled>請選擇</option>
          : !other && !f.options!.some((o) => o.value === f.value) && <option value={f.value}>{f.value}</option>}
        {f.options!.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}</select>}
      {/* 資金用途選「其他」：另填用途說明（存成 purpose_note） */}
      {f.key === "purpose" && (other || f.value === "other") && <input type="text" className="note" aria-label="其他資金用途" placeholder="請簡述資金用途" disabled={locked} maxLength={30} value={note}
        onChange={(e) => setNote(e.target.value)} onBlur={() => { if (note.trim() && note !== (f.note ?? "")) send("field", { key: "purpose", value: "other", note: note.trim() }); }}
        onKeyDown={(e) => { if (e.key === "Enter" && !e.nativeEvent.isComposing) e.currentTarget.blur(); }} />}
      {f.kind === "text" && <input id={`f-${f.key}`} type="text" disabled={locked} maxLength={200} value={t}
        onChange={(e) => setT(e.target.value)} onBlur={() => { if (t.trim() && t !== shown) set(t); }}
        onKeyDown={(e) => { if (e.key === "Enter" && !e.nativeEvent.isComposing) e.currentTarget.blur(); }} />}
      {f.kind === "number" && <span className="unit"><input id={`f-${f.key}`} type="number" min={0} step="any" disabled={locked} value={t} onChange={(e) => setT(e.target.value)}
        onBlur={() => {
          if (t !== shown && (t !== "" || f.clearable)) set(t === "" ? null : Math.round(Number(t) * (f.scale ?? 1)));
        }} onKeyDown={(e) => { if (e.key === "Enter") e.currentTarget.blur(); }} />{f.unit}</span>}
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
function CalcView({ c, focus, live }: P) {
  const d = c.data;
  const rows = ((live.card ?? d).rows) as [string, string][];
  const body = <dl className="nums big">{rows.map(([k, v]) => <div key={k}><dt>{k}</dt><dd><Txt t={v} /></dd></div>)}</dl>;
  return (
    <div className={`calc${hl(focus, "fee")}`} data-f="fee">
      <div className="row"><b>{displayName(d.name)}</b>{d.code && <Code c={d.code} />}</div>
      {live.card && live.facts ? <FactsProvider value={live.facts}>{body}</FactsProvider> : body}
    </div>
  );
}

// ---------- product_cards ----------
interface Card { code: string; link_code?: boolean; name: string; summary: string; nums: [string, string][]; more: [string, string][]; conditions: string[]; why: string[]; selected: boolean; cashflow?: LoanComparison | null }
function CardsView({ c, send }: P) {
  const d = c.data as { cards: Card[]; locked: boolean };
  return <>{d.cards.map((p) => (
    <article key={p.code} className={p.selected ? "card sel" : "card"}>
      <div className="row"><h3>{displayName(p.name)}</h3>{p.link_code !== false && <Code c={p.code} />}</div>
      <p><Txt t={noGloss(p.summary)} /></p>
      <dl className="nums plan">{p.nums.map(([k, v]) => <div key={k}><dt>{k}</dt><dd><Txt t={v} /></dd></div>)}</dl>
      {p.cashflow && <LoanCashflow comparison={p.cashflow} />}
      <div className="row"><span className="cond">{p.conditions.map((x) => <i key={x}>{displayText(x)}</i>)}</span>
        {p.selected ? <b className="ok">✓ 已選擇</b> : !d.locked && <button className="btn primary" onClick={() => send("select", { code: p.code })}>選擇方案</button>}</div>
      <Fold><dl className="nums three">{p.more.map(([k, v]) => <div key={k}><dt>{k}</dt><dd><Txt t={v} /></dd></div>)}</dl><ul>{p.why.map((w) => <li key={w}><Txt t={w} /></li>)}</ul></Fold>
    </article>))}</>;
}

// ---------- checklist ----------
function ChecklistView({ c, send, focus }: P) {
  const ui = useUi();
  const ev = useEvidence();
  const d = c.data as { items: DocItem[]; received: number; total: number; editable: boolean; groups: string[]; extras: { key: string; name: string; file: string | null }[] };
  return (
    <>
      <div className="row sum"><b className="count">{d.received}<small>／{d.total}</small></b><span className="meter"><i style={{ width: `${(d.received / d.total) * 100}%` }} /></span></div>
      {d.groups.map((g) => {
        const list = d.items.filter((i) => i.group === g);
        return list.length > 0 && <Fold key={g} open label={<>{g}<em>{list.filter((i) => i.status === "received").length}／{list.length}</em></>}>
          {list.map((i) => (
            <div key={i.code} className={`doc${i.status === "expired" ? " bad" : ""}${hl(focus, i.code)}`} data-f={i.code}>
              <Status s={i.status} />
              <div className="grow"><span className="tip" tabIndex={0} aria-describedby={`tip-${i.code}`}><b>{displayName(i.plain_name)}</b>
                <span className="bubble" role="tooltip" id={`tip-${i.code}`}>{displayText(i.desc)}{i.status === "missing" && <><br />取得管道：{displayText(i.where)}</>}</span></span>
                {i.file && !i.form ? <div><button className={i.status === "expired" ? "link sm old" : "link sm"} onClick={() => ev.openDoc(i.source, i.plain_name)}>{displayName(i.file)}</button></div> : null}
                {i.status === "expired" ? (i.got ? <div className="why">期別不符：已上傳 {i.got}；應為最近兩期 {i.need}，請重新上傳</div> : <div className="sub">{displayText(i.todo)}</div>) : null}</div>
              {i.form && <button className="btn sm" onClick={() => ui.openForm(i.code)}>檢視表單</button>}
              {d.editable && (i.prefill ? i.status !== "received" && <button className="btn sm primary" onClick={() => send("load", { code: i.code })}>{i.load_label ?? "確認文件"}</button>
                : <Upload again={!!i.file} done={i.status === "received"} run={() => send("load", { code: i.code })} />)}
            </div>))}
        </Fold>;
      })}
      {d.extras.length > 0 && <Fold open label={<>評估待補文件<em>{d.extras.filter((x) => x.file).length}／{d.extras.length}</em></>}>
        {d.extras.map((x) => <div key={x.key} className={`doc${hl(focus, x.key)}`} data-f={x.key}><Status s={x.file ? "received" : "missing"} />
          <div className="grow"><b>{displayName(x.name)}</b>{x.file && <div className="sub">{displayName(x.file)}</div>}</div>
          {d.editable && <Upload again={!!x.file} done={!!x.file} run={() => send("load_extra", { key: x.key })} />}</div>)}
      </Fold>}
    </>
  );
}

function Upload({ again, done, run }: { again: boolean; done: boolean; run: () => Promise<void> }) {
  const [busy, setBusy] = useState(false);
  const go = async () => { setBusy(true); await new Promise((r) => setTimeout(r, 500)); await run(); setBusy(false); };
  return <button className={done ? "btn sm" : "btn sm primary"} disabled={busy} onClick={go}>{busy ? "上傳中" : again ? "重新上傳" : "上傳文件"}</button>;
}

// ---------- health_lights ----------
interface Issue { key: string; light: Light; title: string; data: string; need: string; done: boolean }
interface Health {
  consent: boolean; can_check: boolean; editable: boolean; year: number; flow_light: Light; flow_max: string; flows: { label: string; value: number; text: string; code: string | null }[];
  lights: { key: string; label: string; note: string; light: Light; reasons: string[] }[]; issues: Issue[];
}
function HealthView({ c, send, focus }: P) {
  const d = c.data as Health;
  const [at, setAt] = useState(0);
  if (!d.consent) return <div className={`center-btn${hl(focus, "consent")}`} data-f="consent"><button className="btn primary lg" disabled={!d.can_check} onClick={() => send("consent")}>同意查詢聯徵並開始初步徵信評估</button></div>;
  const max = Math.max(...d.flows.map((f) => f.value));
  // 營收勾稽：放在「財報與 401 營收差異」那一頁；該項正常時收進「正常項目」
  const flows = (
    <div className="card">
      <div className="row"><h3>營收勾稽結果（{d.year} 年）</h3><Lamp l={d.flow_light} /></div>
      {d.flows.map((f) => <div key={f.label} className="flow"><span>{displayText(f.label)}{f.code && <> <Code c={f.code} /></>}</span><div><i style={{ width: `${(f.value / max) * 100}%` }} /></div><b><Txt t={f.text} /></b></div>)}
      <b><Txt t={d.flow_max} /></b>
    </div>
  );
  const yellow = d.issues.filter((i) => i.light === "yellow");
  const green = d.issues.filter((i) => i.light === "green");
  const flowsHere = yellow.some((i) => i.key === "X-01");
  const n = yellow.length;
  const k = Math.min(at, Math.max(n - 1, 0));
  const cur = yellow[k];
  const allDone = yellow.every((i) => i.done);
  // 上傳這一項的待補文件後，自動翻到下一個還沒處理的項目
  const upload: Send = async (event, value) => {
    await send(event, value);
    if (event !== "load_extra") return;
    const next = yellow.findIndex((i, j) => j !== k && !i.done);
    if (next >= 0) setAt(next);
  };
  return (
    <>
      <div data-f="issues" className={`issues${hl(focus, "issues")}`}>
        {n > 0 ? (
          <>
            <div className="row"><h3 className="grow">待確認 {k + 1}／{n}</h3><span>已處理 {yellow.filter((i) => i.done).length}／{n}</span></div>
            <IssueCard key={cur.key} i={cur} editable={d.editable} send={upload} />
            {cur.key === "X-01" && flows}
            <div className="row end">
              <button className="btn sm" disabled={k === 0} onClick={() => setAt(k - 1)}>上一項</button>
              <button className="btn sm" disabled={k >= n - 1} onClick={() => setAt(k + 1)}>下一項</button>
            </div>
            {allDone && <b className="ok">待確認項目已全部處理，請按「下一步」進入送出申請。</b>}
          </>
        ) : <b className="ok">無待確認項目，請按「下一步」進入送出申請。</b>}
      </div>
      <Fold label={<>正常項目（{green.length + (flowsHere ? 0 : 1)}）</>}>
        <div className="issues">{!flowsHere && flows}{green.map((i) => <IssueCard key={i.key + i.light} i={i} editable={d.editable} send={send} />)}</div>
      </Fold>
      <Fold label="5P 評估總覽">
        <div className="lights">{d.lights.map((l) => <div key={l.key} className="light"><Lamp l={l.light} /><b>{l.label}</b><small>（{l.note}）</small><Fold><ul>{l.reasons.map((r) => <li key={r}><Txt t={r} /></li>)}</ul></Fold></div>)}</div>
      </Fold>
    </>
  );
}
/** 固定三行：【標籤】項目／數據／待補文件（可點，直接上傳）。 */
function IssueCard({ i, editable, send }: { i: Issue; editable: boolean; send: Send }) {
  return (
    <div className={`issue ${i.light}`}><div className="grow">
      <b>【{i.light === "green" ? "正常" : "待確認"}】{displayText(i.title)}</b>
      {i.data && <div><Txt t={i.data} /></div>}
      {i.need && <div>待補文件：{i.done || !editable ? <>{displayText(i.need)}{i.done && <b className="ok">　✓ 已備妥</b>}</> : <button className="link" onClick={() => send("load_extra", { key: i.key })}>{displayText(i.need)}</button>}</div>}
    </div>{i.key === "cap" && editable && <button className="btn sm" onClick={() => send("open", { panel: "terms" })}>調整金額</button>}</div>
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
        {!open ? <div className="row"><span className="grow">{displayText(q.answer)}</span>{!locked && <button className="link sm" onClick={() => { setEdit(true); set(q.answer); }}>修改</button>}</div> : <>
          <div className="chips">{q.choices.map((x) => <button key={x} className="chip" onClick={() => go(x)}>{displayText(x)}</button>)}</div>
          <div className="row"><input className="grow" value={v} maxLength={300} aria-label="回覆內容" onChange={(e) => set(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter" && !e.nativeEvent.isComposing && v.trim()) go(v); }} />
            <button className="btn sm primary" disabled={!v.trim()} onClick={() => go(v)}>送出回覆</button></div></>}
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
      <div className="mini"><Sheet f={d.form} showDate={ui.customerPath !== PERSONAL_LOAN_PATH} /></div>
      <div className="row end"><button className="btn" onClick={() => ui.openForm(d.code)}>檢視表單</button>
        {d.needed && (d.done ? <b className="ok">✓ 已確認</b> : d.editable && <button className="btn primary" onClick={() => send("load", { code: d.code })}>確認文件</button>)}</div>
    </>
  );
}

const VIEWS: Record<string, (p: P) => React.ReactNode> = {
  form: FormView, slider: SliderView, calc_card: CalcView, product_cards: CardsView, checklist: ChecklistView, health_lights: HealthView, question_answer: QaView, doc_preview: PreviewView,
  ba_form: BaForm, ubo_table: UboTable, booking: Booking, // 企業開戶
  roster_table: RosterTable, payfile: PayFile, // 薪資轉帳
  lc_check: LcCheck, // 進口開狀
};
