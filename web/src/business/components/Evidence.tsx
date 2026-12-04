// 照抄自組員客戶端 repo（AI 金融夥伴）frontend/src/components/Evidence.tsx，來源 commit 7b59d45；改動見 web/src/business/CustomerApp.tsx 檔頭。
// F-40 出處：可點的數字與原始憑證檢視器（共用元件，不限企業貸款）
import { displayName, displayText } from "../../lib/displayText";
import { createContext, Fragment, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { call, SOURCE_IMG_BASE } from "../api";
import type { Fact, Facts, Source } from "../types";

/** 同一個數字用到的多個來源各用一個顏色；算式裡的數字與憑證上的色塊同色。 */
const COLORS = ["#c8161d", "#1769aa", "#2e8b57", "#b26a00", "#7a3fa0", "#00838f"];
const MARK = /⟦([^|⟧]*)\|([^⟧]*)⟧/g;

interface Tab { key: string; title: string; label: string; src: Source | null; field: string; value?: string; color: string }
interface Ev {
  open: (fid: string, facts: Facts) => void;
  openDoc: (docIds: string[], title: string) => void;
  hover: (fid: string | null, facts?: Facts) => void;
  /** 這個數字有沒有對應的原始文件（憑證頁）；沒有就顯示純文字，不能點也不能懸停 */
  has: (fid: string, facts: Facts) => boolean;
  active: string | null;
}
const Ctx = createContext<Ev>(null!);
const FactsCtx = createContext<Facts>({});
export const FactsProvider = FactsCtx.Provider;
export const useEvidence = () => useContext(Ctx);

export function EvidenceProvider({ children }: { children: (viewer: ReactNode) => ReactNode }) {
  const [sources, setSources] = useState<Record<string, Source>>({});
  const [cur, setCur] = useState<{ fid: string; facts: Facts; docs?: { ids: string[]; title: string } } | null>(null);
  const [sel, setSel] = useState("");
  const [flash, setFlash] = useState(0);
  useEffect(() => { call<Record<string, Source>>("/sources").then(setSources).catch(() => {}); }, []);
  useEffect(() => {
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape" && !document.querySelector(".business-root .scrim")) setCur(null); };
    addEventListener("keydown", esc);
    return () => removeEventListener("keydown", esc);
  }, []);

  const show = (fid: string, facts: Facts) => { setCur({ fid, facts }); setSel(""); setFlash((n) => n + 1); };
  const ev: Ev = {
    active: cur?.fid ?? null,
    open: show,
    openDoc: (ids, title) => { setCur({ fid: "", facts: {}, docs: { ids, title } }); setSel(""); },
    hover: (fid, facts) => { if (cur && fid && facts && facts[fid]) { if (fid !== cur.fid) show(fid, facts); else setFlash((n) => n + 1); } },
    has: (fid, facts) => !!facts[fid]?.evidence.some((k) => !!sources[k.split("#")[0]]),
  };
  return <Ctx.Provider value={ev}>{children(cur && <Viewer key={cur.docs?.title} cur={cur} sources={sources} sel={sel} setSel={setSel} flash={flash} close={() => setCur(null)} />)}</Ctx.Provider>;
}

function tabsOf(evidence: string[], sources: Record<string, Source>, colorOf: (k: string) => string): Tab[] {
  return evidence.map((k) => {
    const [doc, a, b] = k.split("#");
    if (doc === "INPUT") return { key: k, title: "貴公司填寫", label: a, src: null, field: "", value: b, color: colorOf(k) };
    const s = sources[doc];
    return { key: k, title: s?.title ?? doc, label: s?.fields[a]?.label ?? "", src: s ?? null, field: a, color: colorOf(k) };
  });
}

function Viewer({ cur, sources, sel, setSel, flash, close }: {
  cur: { fid: string; facts: Facts; docs?: { ids: string[]; title: string } }; sources: Record<string, Source>; sel: string; setSel: (k: string) => void; flash: number; close: () => void;
}) {
  const fact: Fact | undefined = cur.facts[cur.fid];
  // 算式裡每個數字一個顏色，對應到它的來源
  const parts = useMemo(() => [...new Set([...(fact?.formula ?? "").matchAll(MARK)].map((m) => m[2]))], [fact]);
  const partColor = (fid: string) => COLORS[Math.max(0, parts.indexOf(fid)) % COLORS.length];
  const colorOf = (k: string) => {
    const p = parts.find((x) => cur.facts[x]?.evidence.includes(k));
    return p ? partColor(p) : COLORS[0];
  };
  const tabs: Tab[] = cur.docs
    ? cur.docs.ids.map((id) => ({ key: id, title: sources[id]?.title ?? id, label: "", src: sources[id] ?? null, field: "", color: COLORS[0] }))
    : tabsOf(fact?.evidence ?? [], sources, colorOf);
  const t = tabs.find((x) => x.key === sel) ?? tabs[0];
  const body = useRef<HTMLDivElement>(null);
  const box = useRef<HTMLDivElement>(null);
  const tabRef = useRef<HTMLButtonElement>(null);
  const [loaded, setLoaded] = useState("");
  useEffect(() => {
    tabRef.current?.scrollIntoView({ block: "nearest", inline: "nearest" });
    const b = box.current, c = body.current;
    if (b && c) c.scrollTo({ top: Math.max(0, b.offsetTop - c.clientHeight / 3), behavior: "smooth" });
  }, [t?.key, flash, loaded]);
  if (!t) return null;
  const same = t.src && !cur.docs ? tabs.filter((x) => x.src === t.src) : [t];
  return (
    <aside className="viewer" role="dialog" aria-label="原始憑證">
      <div className="viewer-h">
        <div className="grow"><b>{displayName(cur.docs ? cur.docs.title : t.title)}</b>{t.src && <span>第 1 頁／共 1 頁</span>}</div>
        <button className="x" aria-label="關閉" onClick={close}>✕</button>
      </div>
      {fact?.formula && <div className="formula"><b>{fact.text}</b> ＝ <Colored text={fact.formula} color={partColor} facts={cur.facts} pick={(fid) => {
        const k = cur.facts[fid]?.evidence[0];
        if (k && tabs.some((x) => x.key === k)) setSel(k);
      }} /></div>}
      {tabs.length > 1 && <div className="vtabs" role="tablist">{tabs.map((x) => (
        <button key={x.key} ref={x.key === t.key ? tabRef : undefined} role="tab" aria-selected={x.key === t.key} className={x.key === t.key ? "on" : ""} style={{ "--c": x.color } as React.CSSProperties} onClick={() => setSel(x.key)}>
          <i />{x.title}{x.label && !x.title.includes(x.label) && tabs.filter((y) => y.title === x.title).length > 1 ? `・${x.label}` : ""}</button>))}</div>}
      <div className="viewer-b" ref={body}>
        {t.src ? (
          <div className="page">
            <img src={`${SOURCE_IMG_BASE}${t.src.image}`} alt={t.title} style={{ aspectRatio: `1 / ${t.src.ratio}` }} onLoad={() => setLoaded(t.key)} />
            {same.map((x) => {
              const f = x.src?.fields[x.field];
              if (!f) return null;
              const [l, tp, w, h] = f.bbox, on = x.key === t.key;
              return <div key={x.key + (on ? flash : "")} ref={on ? box : undefined} className={on ? "box on" : "box"} data-field={x.field}
                style={{ left: `${l * 100}%`, top: `${tp * 100}%`, width: `${w * 100}%`, height: `${h * 100}%`, "--c": x.color } as React.CSSProperties} />;
            })}
          </div>
        ) : <div className="said"><span>{t.label}</span><b style={{ borderColor: t.color }}>{t.value}</b></div>}
      </div>
    </aside>
  );
}

function Colored({ text, color, facts, pick }: { text: string; color: (fid: string) => string; facts: Facts; pick: (fid: string) => void }) {
  return <>{split(text).map((p, i) => p.fid
    ? <button key={i} className="part" style={{ "--c": color(p.fid) } as React.CSSProperties} disabled={!facts[p.fid]} onClick={() => pick(p.fid!)}>{p.text}</button>
    : <Fragment key={i}>{p.text}</Fragment>)}</>;
}

export function split(t: string): { text: string; fid?: string }[] {
  const out: { text: string; fid?: string }[] = [];
  let at = 0;
  for (const m of t.matchAll(MARK)) {
    if (m.index > at) out.push({ text: t.slice(at, m.index) });
    out.push({ text: m[1], fid: m[2] });
    at = m.index + m[0].length;
  }
  if (at < t.length) out.push({ text: t.slice(at) });
  return out;
}

/** 可點的數字。 */
export function Num({ fid, text, facts }: { fid: string; text: string; facts?: Facts }) {
  const ev = useEvidence();
  const ctx = useContext(FactsCtx);
  const all = facts ?? ctx;
  if (!all[fid]?.evidence.length) return null; // 沒有出處的數字不顯示
  if (!ev.has(fid, all)) return <>{text}</>; // 沒有對應的原始文件：純文字，不連結、不懸停
  return <button type="button" className={ev.active === fid ? "n on" : "n"} onClick={(e) => { e.stopPropagation(); ev.open(fid, all); }}
    onMouseEnter={() => ev.hover(fid, all)}>{text}</button>;
}

/** 文字：標記變成可點數字，方案與文件代碼變成可點。 */
// F-361：顯示時套官網共用過濾（「示範／模擬／虛構」），標記內的數字與代碼不動
export function Rich({ t, facts, code }: { t: string; facts?: Facts; code: (c: string) => ReactNode }) {
  return <>{split(t).map((p, i) => p.fid ? <Num key={i} fid={p.fid} text={p.text} facts={facts} />
    : displayText(p.text).split(/(SME-\d{2}|\bD(?:0\d|10)\b)/g).map((x, j) => (j % 2 ? <Fragment key={`${i}-${j}`}>{code(x)}</Fragment> : <Fragment key={`${i}-${j}`}>{x}</Fragment>)))}</>;
}
