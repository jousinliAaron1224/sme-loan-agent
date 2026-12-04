// 企業開戶的工作頁元件（ba_form、ubo_table、booking）。資料由後端 hydrate，前端不自己算。
import { useEffect, useState } from "react";
import type { Component } from "../../types";
import { Txt } from "../../ui";

type Send = (event: string, value?: Record<string, unknown>) => Promise<void>;
interface P { c: Component; send: Send; focus: string; live?: unknown }
const hl = (focus: string, k: string) => (focus === k ? " hl" : "");

// ---------- ba_form：文字、數字（萬元）、選項 ----------
interface Field { key: string; label: string; mark: string; kind: "text" | "number" | "choice"; value: any; src: string; options: string[]; unit: string; scale?: number }
export function BaForm({ c, send, focus }: P) {
  const d = c.data as { fields: Field[]; consent: boolean | null; locked: boolean; lines?: string[] };
  return (
    <>
      {d.lines?.map((l) => <p key={l}><Txt t={l} /></p>)}
      {d.consent === false && !d.locked && <div className="row consent"><span className="grow">本行依個人資料保護法蒐集貴公司提供之資料，僅用於本次開戶。</span>
        <button className="btn primary" onClick={() => send("consent")}>同意</button></div>}
      {d.fields.map((f) => <Row key={f.key} f={f} locked={d.locked} send={send} focus={focus} />)}
    </>
  );
}
function Row({ f, locked, send, focus }: { f: Field; locked: boolean; send: Send; focus: string }) {
  const scale = f.kind === "number" ? f.scale ?? 10000 : 1;
  const shown = f.value == null ? "" : f.kind === "number" ? String(f.value / scale) : String(f.value);
  const [t, setT] = useState(shown);
  useEffect(() => setT(shown), [shown]);
  const commit = () => { if (t.trim() !== "" && t !== shown) send("field", { key: f.key, value: f.kind === "number" ? Math.round(Number(t) * scale) : t.trim() }); };
  return (
    <div className={`field ${f.src}${hl(focus, f.key)}`} data-f={f.key}>
      <label htmlFor={`ba-${f.key}`}><Txt t={f.mark} /></label>
      {f.kind === "choice" ? <div className="chips" id={`ba-${f.key}`}>{f.options.map((o) => (
        <button key={o} type="button" disabled={locked} aria-pressed={o === f.value} className={o === f.value ? "chip on" : "chip"} onClick={() => send("field", { key: f.key, value: o })}>{o}</button>))}</div>
        : <span className="unit"><input id={`ba-${f.key}`} type={f.kind === "number" ? "number" : "text"} disabled={locked} value={t} onChange={(e) => setT(e.target.value)}
            onBlur={commit} onKeyDown={(e) => { if (e.key === "Enter" && !e.nativeEvent.isComposing) e.currentTarget.blur(); }} />{f.unit}</span>}
    </div>
  );
}

// ---------- ubo_table：股東名冊＋實質受益人結果 ----------
interface Holder { name: string; pct: number | string; natural: boolean; mark?: string }
export function UboTable({ c, send, focus }: P) {
  const d = c.data as { rows: Holder[]; result: string; locked: boolean };
  const [rows, setRows] = useState<Holder[]>(d.rows);
  useEffect(() => setRows(d.rows), [JSON.stringify(d.rows)]); // eslint-disable-line
  const save = (next: Holder[]) => {
    setRows(next);
    const ok = next.filter((r) => r.name.trim() && String(r.pct) !== "");
    if (ok.length === next.length && ok.length) send("holders", { rows: ok.map((r) => ({ name: r.name.trim(), pct: Number(r.pct), natural: r.natural })) });
  };
  const set = (i: number, k: keyof Holder, v: unknown) => setRows(rows.map((r, j) => (j === i ? { ...r, [k]: v } : r)));
  return (
    <div className={`ubo${hl(focus, "rows")}`} data-f="rows">
      <table className="ff grid"><thead><tr><th>股東姓名</th><th>持股比例（%）</th><th>身分</th>{!d.locked && <th />}</tr></thead>
        <tbody>{rows.map((r, i) => (
          <tr key={i}>
            <td><input aria-label="股東姓名" value={r.name} disabled={d.locked} onChange={(e) => set(i, "name", e.target.value)} onBlur={() => save(rows)} /></td>
            <td><input aria-label="持股比例" type="number" value={r.pct} disabled={d.locked} onChange={(e) => set(i, "pct", e.target.value)} onBlur={() => save(rows)} /></td>
            <td><div className="chips">{[true, false].map((n) => <button key={String(n)} type="button" disabled={d.locked} className={r.natural === n ? "chip on" : "chip"}
              onClick={() => save(rows.map((x, j) => (j === i ? { ...x, natural: n } : x)))}>{n ? "自然人" : "法人"}</button>)}</div></td>
            {!d.locked && <td><button className="btn sm" onClick={() => save(rows.filter((_, j) => j !== i))}>刪除</button></td>}
          </tr>))}</tbody></table>
      {!d.locked && <div className="row"><button className="btn sm" onClick={() => setRows([...rows, { name: "", pct: "", natural: true }])}>新增股東</button></div>}
      {d.result && <b><Txt t={d.result} /></b>}
    </div>
  );
}

// ---------- booking：分行、日期、時段、辦理人 ----------
export function Booking({ c, send, focus }: P) {
  const d = c.data as { value: Record<string, string>; branches: string[]; dates: { value: string; label: string }[]; times: string[]; who: string[]; carry: string[]; locked: boolean };
  const group = (key: string, label: string, opts: { value: string; label: string }[]) => (
    <div className={`field${hl(focus, key)}`} data-f={key}><label>{label}</label><div className="chips">{opts.map((o) => (
      <button key={o.value} type="button" disabled={d.locked} aria-pressed={d.value[key] === o.value} className={d.value[key] === o.value ? "chip on" : "chip"}
        onClick={() => send("booking", { key, value: o.value })}>{o.label}</button>))}</div></div>);
  const plain = (xs: string[]) => xs.map((x) => ({ value: x, label: x }));
  return (
    <>
      {group("branch", "分行", plain(d.branches))}
      {group("date", "日期", d.dates)}
      {group("time", "時段", plain(d.times))}
      {group("who", "辦理人", plain(d.who))}
      <div className="field"><label>攜帶文件</label><span>{d.carry.join("、")}（正本）</span></div>
    </>
  );
}
