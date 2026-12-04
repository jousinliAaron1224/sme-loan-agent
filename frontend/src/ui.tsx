import { createContext, Fragment, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { call, NeedConfirm, range, wan } from "./api";
import type { Confirm, DocItem, Form, Light, Msg, Product, Source } from "./types";

// ---------- 全站共用：側欄、確認視窗、錯誤訊息、表單預覽 ----------
interface Ui {
  openCode: (code: string, caseId?: string) => void;
  openKb: (id: string) => void;
  openForm: (path: string) => void;
  confirm: (c: Confirm, run: () => Promise<unknown>) => void;
  fail: (e: unknown) => void;
}
const Ctx = createContext<Ui>(null!);
export const useUi = () => useContext(Ctx);

export function UiProvider({ children }: { children: ReactNode }) {
  const [drawer, setDrawer] = useState<{ kind: "code" | "kb"; id: string; caseId?: string } | null>(null);
  const [form, setForm] = useState<string | null>(null);
  const [ask, setAsk] = useState<{ c: Confirm; run: () => Promise<unknown> } | null>(null);
  const [err, setErr] = useState("");
  useEffect(() => {
    if (!err) return;
    const t = setTimeout(() => setErr(""), 5000);
    return () => clearTimeout(t);
  }, [err]);
  useEffect(() => {
    const esc = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      if (ask) setAsk(null); else if (drawer) setDrawer(null); else setForm(null);
    };
    addEventListener("keydown", esc);
    return () => removeEventListener("keydown", esc);
  }, [ask, drawer]);
  const ui: Ui = {
    openCode: (id, caseId) => setDrawer({ kind: "code", id, caseId }),
    openKb: (id) => setDrawer({ kind: "kb", id }),
    openForm: setForm,
    confirm: (c, run) => setAsk({ c, run }),
    fail: (e) => setErr(e instanceof Error ? e.message : String(e)),
  };
  return (
    <Ctx.Provider value={ui}>
      {children}
      {form && <FormModal path={form} onClose={() => setForm(null)} />}
      {drawer && (
        <Fragment>
          <div className="scrim" onClick={() => setDrawer(null)} />
          <aside className="drawer" role="dialog" aria-modal="true">
            <button className="x" aria-label="關閉" onClick={() => setDrawer(null)}>✕</button>
            {drawer.kind === "kb" ? <KbView id={drawer.id} /> : /^SME/.test(drawer.id) ? <ProductView code={drawer.id} /> :
              <DocView code={drawer.id} caseId={drawer.caseId} />}
          </aside>
        </Fragment>
      )}
      {ask && <ConfirmModal ask={ask} onClose={() => setAsk(null)} fail={ui.fail} />}
      {err && <div className="toast" role="alert" onClick={() => setErr("")}>{err}</div>}
    </Ctx.Provider>
  );
}

function ConfirmModal({ ask, onClose, fail }: { ask: { c: Confirm; run: () => Promise<unknown> }; onClose: () => void; fail: (e: unknown) => void }) {
  const [busy, setBusy] = useState(false);
  return (
    <div className="scrim center">
      <div className="modal" role="dialog" aria-modal="true">
        <h3>{ask.c.title}</h3>
        <ul>{ask.c.lines.map((l, i) => <li key={i}><Txt t={l} /></li>)}</ul>
        <div className="row end">
          <button className="btn" onClick={onClose}>取消</button>
          <button className="btn primary" autoFocus disabled={busy} onClick={async () => {
            setBusy(true);
            try { await ask.run(); } catch (e) { fail(e); }
            onClose();
          }}>確認</button>
        </div>
      </div>
    </div>
  );
}

/** 執行動作；後端要求確認時跳出確認視窗，確認後帶 confirm 再送一次。 */
export function useAct() {
  const ui = useUi();
  return async (path: string, body: Record<string, unknown>, done: (r: any) => void) => {
    try {
      done(await call<any>(path, body));
    } catch (e) {
      if (e instanceof NeedConfirm) ui.confirm(e.payload, async () => done(await call<any>(path, { ...body, confirm: true })));
      else ui.fail(e);
    }
  };
}

// ---------- 小元件 ----------
export const LIGHT_TEXT: Record<Light, string> = { red: "紅燈", yellow: "黃燈", green: "綠燈" };
export const Dot = ({ l }: { l: Light }) => <span className={`dot ${l}`} role="img" aria-label={LIGHT_TEXT[l]} />;

export function Code({ c, caseId }: { c: string; caseId?: string }) {
  const ui = useUi();
  return <button className="code" onClick={(e) => { e.stopPropagation(); ui.openCode(c, caseId); }}>{c}</button>;
}

/** 文字裡的方案代碼、文件代碼變成可點。 */
export function Txt({ t, caseId }: { t: string; caseId?: string }) {
  return <>{t.split(/(SME-\d{2}|\bD(?:0\d|10)\b)/g).map((p, i) => (i % 2 ? <Code key={i} c={p} caseId={caseId} /> : <Fragment key={i}>{p}</Fragment>))}</>;
}

export function Fold({ label = "為什麼", children, open = false }: { label?: ReactNode; children: ReactNode; open?: boolean }) {
  const [o, set] = useState(open);
  return (
    <div className="fold">
      <button className="fold-h" aria-expanded={o} onClick={() => set(!o)}><i aria-hidden="true">{o ? "▾" : "▸"}</i>{label}</button>
      {o && <div className="fold-b">{children}</div>}
    </div>
  );
}

const SRC_DOC: Record<string, string> = { 財報: "D04", "401": "D05", 授信申請書: "D01", 公司登記資料: "D02", 擔保品資料: "D06", 保證人資料: "D10", 信保規則: "D09" };
export function Sources({ list, caseId }: { list: string[]; caseId?: string }) {
  const flat = [...new Set(list.flatMap((s) => s.split("、")))];
  return <div className="srcs">{flat.map((s) => <span key={s}>{s}{SRC_DOC[s] && <> <Code c={SRC_DOC[s]} caseId={caseId} /></>}</span>)}</div>;
}

function useGet<T>(path: string) {
  const ui = useUi();
  const [d, set] = useState<T | null>(null);
  useEffect(() => { set(null); call<T>(path).then(set).catch(ui.fail); /* eslint-disable-next-line */ }, [path]);
  return d;
}

function ProductView({ code }: { code: string }) {
  const p = useGet<Product>(`/products/${code}`);
  if (!p) return null;
  const g = p.guarantee;
  return (
    <>
      <div className="eyebrow">{p.code}</div>
      <h2>{p.name}</h2>
      <p>{p.plain_summary}</p>
      <dl className="kv">
        <dt>適用對象</dt><dd>{p.target}</dd>
        <dt>額度</dt><dd>最高 {wan(p.amount_max)}</dd>
        <dt>期限</dt><dd>最長 {p.tenor_months_max} 個月</dd>
        <dt>年利率</dt><dd>{p.rate_range[0]}%–{p.rate_range[1]}%</dd>
        <dt>信保</dt><dd>{g.required ? `保證 ${g.ratio * 10} 成，手續費年率 ${+(g.fee_rate_range[0] * 100).toFixed(2)}%–${+(g.fee_rate_range[1] * 100).toFixed(2)}%` : g.ratio ? `可搭配，保證 ${g.ratio * 10} 成` : "不需要"}</dd>
        <dt>條件</dt><dd>{p.conditions.join("、")}</dd>
        <dt>應備文件</dt><dd>{p.documents.map((d) => <div key={d.code}><Code c={d.code} /> {d.plain_name}</div>)}</dd>
        <dt>出處</dt><dd><a href={p.source} target="_blank" rel="noreferrer">國發會公開資料</a></dd>
      </dl>
    </>
  );
}

const STATUS = { received: "已收", missing: "缺", expired: "過期" } as const;
function DocView({ code, caseId }: { code: string; caseId?: string }) {
  const ui = useUi();
  const d = useGet<{ code: string; name: string; plain_name: string; where: string; when: string; item: DocItem | null; has_form: boolean }>(
    `/documents/${code}${caseId ? `?case_id=${caseId}` : ""}`);
  if (!d) return null;
  return (
    <>
      <div className="eyebrow">{d.code}</div>
      <h2>{d.plain_name}</h2>
      <dl className="kv">
        <dt>正式名稱</dt><dd>{d.name}</dd>
        <dt>去哪裡拿</dt><dd>{d.where}</dd>
        <dt>什麼時候要</dt><dd>{d.when}</dd>
        {d.item && <><dt>狀態</dt><dd><Status s={d.item.status} /></dd></>}
        {d.item?.file && <><dt>檔案</dt><dd>{d.item.file}</dd></>}
        {d.item?.todo && <><dt>要做的事</dt><dd>{d.item.todo}</dd></>}
      </dl>
      {caseId && d.has_form && <button className="btn" onClick={() => ui.openForm(`/cases/${caseId}/forms/${code}`)}>看表單</button>}
    </>
  );
}
export const Status = ({ s, label }: { s: DocItem["status"]; label?: string }) => <span className={`st ${s}`}>{label ?? STATUS[s]}</span>;

function KbView({ id }: { id: string }) {
  const d = useGet<{ title: string; category: string; body: string }>(`/kb/${id}`);
  if (!d) return null;
  return <><div className="eyebrow">{d.category}</div><h2>{d.title}</h2><Markdown t={d.body} /></>;
}

const inline = (s: string) => s.split(/\*\*(.+?)\*\*/g).map((p, i) => (i % 2 ? <b key={i}>{p}</b> : <Txt key={i} t={p} />));
export function Markdown({ t }: { t: string }) {
  const out: ReactNode[] = [];
  const lines = t.split("\n");
  for (let i = 0; i < lines.length; i++) {
    const l = lines[i];
    if (!l.trim()) continue;
    if (l.startsWith("#")) out.push(<h4 key={i}>{l.replace(/^#+\s*/, "")}</h4>);
    else if (l.startsWith("|")) {
      const rows: string[][] = [];
      for (; i < lines.length && lines[i].startsWith("|"); i++)
        if (!/^\|[\s:|-]+\|$/.test(lines[i])) rows.push(lines[i].slice(1, -1).split("|").map((x) => x.trim()));
      i--;
      out.push(<table key={i} className="tbl"><tbody>{rows.map((r, j) => <tr key={j}>{r.map((c, k) => (j ? <td key={k}>{inline(c)}</td> : <th key={k}>{c}</th>))}</tr>)}</tbody></table>);
    } else if (/^\s*(-|\d+\.)\s/.test(l)) out.push(<div key={i} className="li">{inline(l.replace(/^\s*-\s/, "・"))}</div>);
    else out.push(<p key={i}>{inline(l)}</p>);
  }
  return <div className="md">{out}</div>;
}

// ---------- 正式表單 ----------
function FormModal({ path, onClose }: { path: string; onClose: () => void }) {
  const f = useGet<Form>(path);
  return (
    <div className="scrim formwrap" onClick={onClose}>
      <div className="formbar" onClick={(e) => e.stopPropagation()}>
        <button className="btn" onClick={() => window.print()}>列印／存 PDF</button>
        <button className="btn" onClick={onClose}>關閉</button>
      </div>
      <div onClick={(e) => e.stopPropagation()}>{f && <Sheet f={f} />}</div>
    </div>
  );
}

const isShort = (v: string) => v.length <= 22;
export function Sheet({ f, opinion }: { f: Form; opinion?: ReactNode }) {
  const ui = useUi();
  const src = (s: Source[]) => s.length > 0 && (<>
    <div className="print-src">出處：{s.map((x) => x.label).join("、")}</div>
    <Fold label="出處">
      <div className="srcs">{s.map((x, i) => <span key={i}>{x.kind === "kb" ? <button className="link" onClick={() => ui.openKb(x.ref)}>{x.label}</button> : <Txt t={x.label} caseId={f.case_no} />}</span>)}</div>
    </Fold>
  </>);
  return (
    <article className="sheet print-me">
      <header>
        <div className="sheet-bank">{f.bank}<small>{f.branch}</small></div>
        <h1>{f.title}</h1>
        <div className="sheet-meta"><span>案號：{f.case_no}</span><span>{f.date}</span></div>
      </header>
      {f.blocks.map((b, i) => (
        <section key={i}>
          {b.heading && <h2>{b.heading}</h2>}
          {b.type === "fields" && <table className="ff"><tbody>{pairs(b.rows).map((r, j) => (
            <tr key={j}>{r.map(([k, v]) => <Fragment key={k}><th>{k}</th><td className={b.prefilled ? "pre" : ""} colSpan={r.length === 1 ? 3 : 1}><Txt t={v} caseId={f.case_no} /></td></Fragment>)}</tr>
          ))}</tbody></table>}
          {b.type === "table" && <table className="ff grid"><thead><tr>{b.head.map((h) => <th key={h}>{h}</th>)}</tr></thead>
            <tbody>{b.rows.map((r, j) => <tr key={j}>{r.map((c, k) => <td key={k} className={/^[+-]?[\d,.]+( ?[%元萬天])?$/.test(c) ? "num" : ""}>{c}</td>)}</tr>)}</tbody></table>}
          {b.type === "text" && <p className="pre-text">{b.text}</p>}
          {b.type === "checks" && <table className="ff grid"><thead><tr><th style={{ width: 40 }}>項次</th><th>待確認事項</th><th style={{ width: "34%" }}>查證結果</th></tr></thead>
            <tbody>{b.items.map((x, j) => <tr key={j}><td>{j + 1}</td><td>{x.text}</td><td className={x.answer ? "pre" : ""}>{x.answer}</td></tr>)}</tbody></table>}
          {b.type === "blank" && (opinion ?? <div className="blank">{b.text}</div>)}
          {src(b.sources)}
        </section>
      ))}
      <table className="ff sign"><tbody><tr>{f.sign.map((s) => <th key={s}>{s}</th>)}</tr><tr>{f.sign.map((s) => <td key={s} />)}</tr></tbody></table>
      <footer><span>{f.title}　{f.case_no}</span>{f.ai && <span>AI 協助產生・行員覆核</span>}</footer>
    </article>
  );
}
function pairs(rows: [string, string][]) {
  const out: [string, string][][] = [];
  for (const r of rows) {
    const last = out[out.length - 1];
    if (last && last.length === 1 && isShort(last[0][1]) && isShort(r[1])) last.push(r);
    else out.push([r]);
  }
  return out;
}

// ---------- 對話 ----------
export function ChatLog({ list, me, names, caseId, extra }: { list: Msg[]; me: string; names: Record<string, string>; caseId?: string; extra?: ReactNode }) {
  const end = useRef<HTMLDivElement>(null);
  const ui = useUi();
  useEffect(() => { end.current?.parentElement?.scrollTo({ top: 1e9, behavior: "smooth" }); }, [list.length, extra]);
  return (
    <div className="log" aria-live="polite">
      {list.map((m, i) => (
        <div key={m.id} className={`msg ${m.who === me ? "me" : m.who}`}>
          {m.who !== me && names[m.who] && list[i - 1]?.who !== m.who && <b>{names[m.who]}</b>}
          <div className="bub"><Txt t={m.text} caseId={caseId} />
            {!!m.sources?.length && <Fold label="出處"><div className="srcs">{m.sources.map((s, i) => <button key={i} className="link" onClick={() => ui.openKb(s.ref)}>{s.label}</button>)}</div></Fold>}
          </div>
        </div>
      ))}
      {extra}
      <div ref={end} />
    </div>
  );
}

export function Composer({ placeholder, onSend, busy, children }: { placeholder: string; onSend: (t: string) => void; busy?: boolean; children?: ReactNode }) {
  const [t, set] = useState("");
  const send = () => { if (t.trim() && !busy) { onSend(t.trim()); set(""); } };
  return (
    <div className="composer">
      {children}
      <input value={t} placeholder={placeholder} aria-label={placeholder} maxLength={500} onChange={(e) => set(e.target.value)}
        onKeyDown={(e) => { if (e.key === "Enter" && !e.nativeEvent.isComposing) send(); }} />
      <button className="btn primary" disabled={busy || !t.trim()} onClick={send}>送出</button>
    </div>
  );
}

export { range };
