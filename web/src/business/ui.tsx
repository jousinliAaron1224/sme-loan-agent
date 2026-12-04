// 照抄自組員客戶端 repo（AI 金融夥伴）frontend/src/ui.tsx，來源 commit 7b59d45；改動見 web/src/business/CustomerApp.tsx 檔頭。
import { createContext, Fragment, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { call, NeedConfirm, PERSONAL_LOAN_PATH } from "./api";
import { FactsProvider, Rich, useEvidence } from "./components/Evidence";
import type { Confirm, DocItem, Facts, Form, Light, Msg } from "./types";
import { displayName, displayText } from "../lib/displayText";

interface Ui {
  customerPath: string;
  openCode: (code: string) => void;
  openForm: (code: string) => void;
  confirm: (c: Confirm, run: () => Promise<unknown>) => void;
  fail: (e: unknown) => void;
}
const Ctx = createContext<Ui>(null!);
export const useUi = () => useContext(Ctx);

export function UiProvider({ children, customerPath }: { children: ReactNode; customerPath: string }) {
  const [drawer, setDrawer] = useState<string | null>(null);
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
  const ui: Ui = { customerPath, openCode: setDrawer, openForm: setForm, confirm: (c, run) => setAsk({ c, run }), fail: (e) => setErr(e instanceof Error ? e.message : String(e)) };
  return (
    <Ctx.Provider value={ui}>
      {children}
      {form && <FormModal code={form} onClose={() => setForm(null)} />}
      {drawer && <><div className="scrim clear" onClick={() => setDrawer(null)} />
        <aside className="drawer" role="dialog" aria-modal="true">
          <button className="x" aria-label="關閉" onClick={() => setDrawer(null)}>✕</button>
          {/^SME/.test(drawer) ? <ProductView code={drawer} close={() => setDrawer(null)} /> : <DocView code={drawer} close={() => setDrawer(null)} />}
        </aside></>}
      {ask && <ConfirmModal ask={ask} onClose={() => setAsk(null)} fail={ui.fail} />}
      {err && <div className="toast" role="alert" onClick={() => setErr("")}>{err}</div>}
    </Ctx.Provider>
  );
}

function ConfirmModal({ ask, onClose, fail }: { ask: { c: Confirm; run: () => Promise<unknown> }; onClose: () => void; fail: (e: unknown) => void }) {
  const [busy, setBusy] = useState(false);
  return (
    <div className="scrim center"><div className="modal" role="dialog" aria-modal="true">
      <h3>{displayName(ask.c.title)}</h3>
      <ul>{ask.c.lines.map((l) => <li key={l}>{displayText(l)}</li>)}</ul>
      <div className="row end"><button className="btn" onClick={onClose}>取消</button>
        <button className="btn primary" autoFocus disabled={busy} onClick={async () => {
          setBusy(true);
          try { await ask.run(); } catch (e) { fail(e); }
          onClose();
        }}>確認</button></div>
    </div></div>
  );
}

/** 執行動作；後端要求確認時跳出確認視窗，確認後再送一次。 */
export function useAct() {
  const ui = useUi();
  return async (path: string, body: Record<string, unknown>, done: (r: any) => void) => {
    try {
      done(await call<any>(path, body));
    } catch (e) {
      if (e instanceof NeedConfirm) {
        const request = path === `${PERSONAL_LOAN_PATH}/event`
          ? { event: e.payload.action, value: e.payload.params }
          : body;
        ui.confirm(e.payload, async () => done(await call<any>(path, { ...request, confirm: true })));
      } else ui.fail(e);
    }
  };
}

// F-361：燈號旁不再重複寫顏色
const LIGHT_TEXT: Record<Light, string> = { yellow: "待確認", green: "正常" };
export const Lamp = ({ l }: { l: Light }) => <span className={`lamp ${l}`}><i />{LIGHT_TEXT[l]}</span>;

export function Code({ c }: { c: string }) {
  const ui = useUi();
  return <button type="button" className="code" onClick={(e) => { e.stopPropagation(); ui.openCode(c); }}>{c}</button>;
}
// F-361：方案摘要不再附名詞解釋括號（資料檔 products.json 照舊，只在顯示時拿掉）
export const noGloss = (s: string) => s.replace(/（信用保證基金提供的保證）/g, "");
export const Txt = ({ t, facts }: { t: string; facts?: Facts }) => <Rich t={t} facts={facts} code={(c) => <Code c={c} />} />;

export function Fold({ label = "判斷依據", children, open = false }: { label?: ReactNode; children: ReactNode; open?: boolean }) {
  const [o, set] = useState(open);
  return (
    <div className="fold">
      <button type="button" className="fold-h" aria-expanded={o} onClick={() => set(!o)}><i aria-hidden="true">{o ? "▾" : "▸"}</i>{label}</button>
      {o && <div className="fold-b">{children}</div>}
    </div>
  );
}

function useGet<T>(path: string) {
  const ui = useUi();
  const [d, set] = useState<T | null>(null);
  useEffect(() => { set(null); call<T>(path).then(set).catch(ui.fail); /* eslint-disable-next-line */ }, [path]);
  return d;
}

interface ProductData { code: string; name: string; target: string; plain_summary: string; amount: string; tenor: string; rate: string; guarantee: string; conditions: string[]; documents: { code: string; plain_name: string }[]; source: string }
function ProductView({ code, close }: { code: string; close: () => void }) {
  const r = useGet<{ product: ProductData; facts: Facts }>(`/products/${code}`);
  if (!r) return null;
  const p = r.product;
  const rows: [string, string][] = [["適用對象", p.target], ["額度上限", p.amount], ["期限上限", p.tenor], ["年利率", p.rate], ["信保", p.guarantee], ["條件", p.conditions.join("、")]];
  return (
    <FactsProvider value={r.facts}>
      <div className="eyebrow">{p.code}</div>
      <h2>{displayName(p.name)}</h2>
      <p onClickCapture={(e) => { if ((e.target as HTMLElement).closest(".n")) setTimeout(close); }}><Txt t={noGloss(p.plain_summary)} /></p>
      <dl className="kv" onClickCapture={(e) => { if ((e.target as HTMLElement).closest(".n")) setTimeout(close); }}>
        {rows.map(([k, v]) => <Fragment key={k}><dt>{k}</dt><dd><Txt t={v} /></dd></Fragment>)}
        <dt>應備文件</dt><dd>{p.documents.map((d) => <div key={d.code}><Code c={d.code} /> {displayName(d.plain_name)}</div>)}</dd>
        <dt>出處</dt><dd><a href={p.source} target="_blank" rel="noreferrer">國發會公開資料</a></dd>
      </dl>
    </FactsProvider>
  );
}

const STATUS = { received: "已備妥", missing: "待補", expired: "需更新" } as const;
// 文件狀態圖示：已備妥＝綠色打勾、待補＝白色空心圓、需更新＝紅色叉叉；文字放 aria-label／title（withText 時圖示旁加文字）
const STATUS_ICON = {
  received: <path d="M4.5 10.5l3.5 3.5 7.5-8" />,
  missing: null,
  expired: <path d="M6 6l8 8M14 6l-8 8" />,
} as const;
export const Status = ({ s, withText = false }: { s: DocItem["status"]; withText?: boolean }) => (
  <span className="st-wrap">
    <span className={`st ${s}`} role="img" aria-label={STATUS[s]} title={STATUS[s]}>
      <svg viewBox="0 0 20 20" width="14" height="14" fill="none" stroke="currentColor" strokeWidth="2.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{STATUS_ICON[s]}</svg>
    </span>
    {withText && <span className="st-text">{STATUS[s]}</span>}
  </span>
);

function DocView({ code, close }: { code: string; close: () => void }) {
  const ui = useUi();
  const ev = useEvidence();
  const prefix = ui.customerPath === PERSONAL_LOAN_PATH ? PERSONAL_LOAN_PATH : "";
  const d = useGet<{ code: string; name: string; plain_name: string; desc: string; where: string; when: string; item: DocItem | null; has_form: boolean; source: string[] }>(`${prefix}/documents/${code}`);
  if (!d) return null;
  return (
    <>
      <div className="eyebrow">{d.code}</div>
      <h2>{displayName(d.plain_name)}</h2>
      <dl className="kv">
        <dt>說明</dt><dd>{displayText(d.desc)}</dd><dt>取得管道</dt><dd>{displayText(d.where)}</dd><dt>適用情形</dt><dd>{displayText(d.when)}</dd>
        {d.item && <><dt>狀態</dt><dd><Status s={d.item.status} withText /></dd></>}
        
      </dl>
      <div className="row">
        {d.has_form && <button className="btn" onClick={() => ui.openForm(code)}>檢視表單</button>}
        {d.item?.file && d.source.length > 0 && !d.has_form && <button className="btn" onClick={() => { close(); ev.openDoc(d.source, d.plain_name); }}>檢視文件</button>}
      </div>
    </>
  );
}

// ---------- 正式表單 ----------
function FormModal({ code, onClose }: { code: string; onClose: () => void }) {
  const { customerPath } = useUi();
  const r = useGet<{ form: Form; facts: Facts }>(`${customerPath}/forms/${code}`);
  return (
    <div className="scrim formwrap" onClick={onClose}>
      <div className="formbar" onClick={(e) => e.stopPropagation()}>
        <button className="btn" onClick={() => window.print()}>列印表單</button><button className="btn" onClick={onClose}>關閉</button>
      </div>
      <div onClick={(e) => e.stopPropagation()} onClickCapture={(e) => { if ((e.target as HTMLElement).closest(".n")) setTimeout(onClose); }}>{r && <FactsProvider value={r.facts}><Sheet f={r.form} showDate={customerPath !== PERSONAL_LOAN_PATH} /></FactsProvider>}</div>
    </div>
  );
}

const plainLen = (v: string) => v.replace(/⟦([^|⟧]*)\|[^⟧]*⟧/g, "$1").length;
export function Sheet({ f, showDate = true }: { f: Form; showDate?: boolean }) {
  return (
    <article className="sheet print-me">
      <header>
        <div className="sheet-bank">{displayName(f.bank)}<small>{displayName(f.branch)}</small></div>
        <h1>{displayName(f.title)}</h1>
        <div className="sheet-meta"><span>案號：{f.case_no}</span>{showDate && <span>{f.date}</span>}</div>
      </header>
      {f.blocks.map((b, i) => (
        <section key={i}>
          {b.heading && <h2>{displayName(b.heading)}</h2>}
          {b.type === "fields" ? <table className="ff"><tbody>{pairs(b.rows).map((r, j) => (
            <tr key={j}>{r.map(([k, v]) => <Fragment key={k}><th>{k}</th><td className="pre" colSpan={r.length === 1 ? 3 : 1}><Txt t={v} /></td></Fragment>)}</tr>))}</tbody></table>
            : b.type === "notes" ? <ol className="sheet-notes">{b.items.map((x, j) => <li key={j}><Txt t={x} /></li>)}</ol>
            : <table className="ff grid"><thead><tr>{b.head.map((h) => <th key={h}>{h}</th>)}</tr></thead><tbody>{b.rows.map((r, j) => <tr key={j}>{r.map((c, k) => <td key={k}><Txt t={c} /></td>)}</tr>)}</tbody></table>}
        </section>
      ))}
      <table className="ff sign"><tbody><tr>{f.sign.map((s) => <th key={s}>{s}</th>)}</tr><tr>{f.sign.map((s) => <td key={s} />)}</tr></tbody></table>
      {f.office && <section className="sheet-office"><h2>以下由本行填寫</h2><table className="ff sign"><tbody><tr>{f.office.map((s) => <th key={s}>{s}</th>)}</tr><tr>{f.office.map((s) => <td key={s} />)}</tr></tbody></table></section>}
      <footer><span>{displayName(f.title)}　{f.case_no}</span><span>AI 協助產生・行員覆核</span></footer>
    </article>
  );
}
function pairs(rows: [string, string][]) {
  const out: [string, string][][] = [];
  for (const r of rows) {
    const last = out[out.length - 1];
    if (last && last.length === 1 && plainLen(last[0][1]) <= 22 && plainLen(r[1]) <= 22) last.push(r);
    else out.push([r]);
  }
  return out;
}

// ---------- 對話 ----------
export function ChatLog({ list, busy, editable, edit, pick }: { list: Msg[]; busy: boolean; editable: Set<string>; edit: (step: string) => void; pick: (t: string) => void }) {
  const end = useRef<HTMLDivElement>(null);
  useEffect(() => { end.current?.parentElement?.scrollTo({ top: 1e9, behavior: "smooth" }); }, [list.length, busy]);
  return (
    <div className="log" aria-live="polite">
      {list.map((m) => <div key={m.id} className={`msg ${m.who === "owner" ? "me" : "agent"}`}><div className="bub"><Txt t={m.text} facts={m.facts} /></div>
        {m.options?.length > 0 && m === list[list.length - 1] && !busy && <Chips options={m.options} pick={pick} />}
        {editable.has(m.step) && m === list.filter((x) => x.step === m.step).pop() && <button className="link sm" onClick={() => edit(m.step)}>修改</button>}</div>)}
      {busy && <div className="msg agent"><div className="bub dots"><i /><i /><i /></div></div>}
      <div ref={end} />
    </div>
  );
}

// 對話選項。結尾是全形冒號的選項（例如「其他：」）點了不直接送出，改出現輸入框由客戶自行輸入，送出「其他：（輸入內容）」
export function Chips({ options, pick }: { options: string[]; pick: (t: string) => void }) {
  const [open, setOpen] = useState<string | null>(null);
  const [t, set] = useState("");
  const free = (o: string) => o.endsWith("：");
  const send = () => { if (open && t.trim()) { pick(open + t.trim()); set(""); setOpen(null); } };
  return (
    <>
      <div className="chips">{options.map((o) => (
        <button key={o} className={open === o ? "chip on" : "chip"} aria-pressed={free(o) ? open === o : undefined}
          onClick={() => (free(o) ? setOpen(open === o ? null : o) : pick(o))}>{displayText(free(o) ? o.slice(0, -1) : o)}</button>))}</div>
      {open && (
        <div className="composer other">
          <input value={t} placeholder="請簡述具體用途" aria-label={open.slice(0, -1)} maxLength={30} autoFocus onChange={(e) => set(e.target.value)}
            onKeyDown={(e) => { if (e.key === "Enter" && !e.nativeEvent.isComposing) send(); }} />
          <button className="btn primary" disabled={!t.trim()} onClick={send}>送出</button>
        </div>
      )}
    </>
  );
}

export function Composer({ placeholder, onSend, busy, big, autoFocus = true }: {
  placeholder: string; onSend: (t: string) => void; busy?: boolean; big?: boolean; autoFocus?: boolean;
}) {
  const [t, set] = useState("");
  const send = () => { if (t.trim() && !busy) { onSend(t.trim()); set(""); } };
  return (
    <div className={big ? "composer big" : "composer"}>
      <input value={t} placeholder={placeholder} aria-label="訊息" maxLength={500} autoFocus={autoFocus} onChange={(e) => set(e.target.value)}
        onKeyDown={(e) => { if (e.key === "Enter" && !e.nativeEvent.isComposing) send(); }} />
      <button className="btn primary" disabled={busy || !t.trim()} onClick={send}>送出</button>
    </div>
  );
}
