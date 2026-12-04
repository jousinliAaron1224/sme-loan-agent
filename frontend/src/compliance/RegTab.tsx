// C2 法規異動（README 15.2.2）：左＝法規動態＋新增；中＝原文（義務句標底色）＋「分析衝擊」「產生通報單」；右＝涵蓋統計＋義務卡片＋受影響商品。
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { CitationDrawer } from "../components/CitationDrawer";
import { ConfirmCard } from "../components/ConfirmCard";
import { StepsPanel, type Turn } from "../components/StepsPanel";
import type { Citation, PendingCard } from "../types";
import { CpError, type CpClient, type CpEvent } from "./cpApi";
import { TextPages, type Focus } from "./DocView";
import type { Mark } from "./highlight";
import { advance, AskDrawer, C2_STEPS, COVERAGE, DEPTS, initSteps, Progress, REG_SOURCES, TOOL_STEP_C2, type StepState } from "./parts";
import { isAgentEvent } from "./ReviewTab";
import type { Coverage, Notice, Obligation, RegUpdate } from "./types";

const COV_CLS: Record<string, string> = { covered: "cp-mark-ok", partial: "cp-mark-warn", missing: "cp-mark-block" };

export function RegTab({ client, regId, onSelect, view, llm, onOpenKb }: {
  client: CpClient;
  regId: string;
  onSelect: (id: string) => void;
  view: "advisor" | "supervisor" | "admin";
  llm: string;
  onOpenKb: (docId: string, hl: string) => void;
}) {
  const [regs, setRegs] = useState<RegUpdate[]>([]);
  const [reg, setReg] = useState<RegUpdate | null>(null);
  const [notices, setNotices] = useState<Notice[]>([]);
  const [running, setRunning] = useState(false);
  const [busy, setBusy] = useState(false);
  const [steps, setSteps] = useState<StepState[]>(initSteps(6));
  const [showProgress, setShowProgress] = useState(false);
  const [side, setSide] = useState<"cards" | "steps">("cards");
  const [active, setActive] = useState("");
  const [focus, setFocus] = useState<Focus | null>(null);
  const [cardScroll, setCardScroll] = useState(0);
  const [citation, setCitation] = useState<Citation | null>(null);
  const [turns, setTurns] = useState<Turn[]>([]);
  const [card, setCard] = useState<PendingCard | null>(null);
  const [msg, setMsg] = useState<{ kind: "ok" | "err" | "info"; text: string } | null>(null);
  const [showNew, setShowNew] = useState(false);
  const [askOpen, setAskOpen] = useState(false);
  const [error, setError] = useState("");
  const nextTurn = useRef(1);
  const errors = useRef<string[]>([]);
  const regRef = useRef(reg);
  regRef.current = reg;
  const signer = view !== "advisor";

  const loadRegs = useCallback(() => client.regs().then(setRegs).catch((e: Error) => setError(e.message)), [client]);
  const loadNotices = useCallback(() => client.notices().then(setNotices).catch(() => undefined), [client]);
  const loadReg = useCallback(
    (id: string) =>
      client.getReg(id).then((r) => {
        setReg(r);
        setRegs((prev) => prev.map((x) => (x.reg_id === r.reg_id ? r : x)));
        return r;
      }),
    [client],
  );

  useEffect(() => {
    setError("");
    loadRegs();
    loadNotices();
  }, [loadRegs, loadNotices]);

  useEffect(() => {
    if (!regId && regs.length) onSelect(regs.find((r) => r.reg_id === "RF-02")?.reg_id ?? regs[0].reg_id);
  }, [regId, regs, onSelect]);

  useEffect(() => {
    if (!regId) return;
    setReg(null);
    setCard(null);
    setMsg(null);
    setActive("");
    setCitation(null);
    setShowProgress(false);
    loadReg(regId).catch((e: Error) => setError(e.message));
  }, [regId, loadReg]);

  useEffect(() => {
    if (cardScroll && active) document.getElementById(`cp-ob-${active}`)?.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }, [cardScroll]);

  const newTurn = (question: string) => {
    const id = nextTurn.current++;
    setTurns((prev) => [...prev, { id, question, events: [] }]);
    return id;
  };

  const handle = (turnId: number) => (e: CpEvent) => {
    if (isAgentEvent(e)) setTurns((prev) => prev.map((t) => (t.id === turnId ? { ...t, events: [...t.events, e] } : t)));
    setSteps((prev) => advance(prev, e, TOOL_STEP_C2));
    if (e.type === "obligations_updated" || e.type === "coverage_updated") setReg(e.reg);
    if (e.type === "confirmation_required") setCard({ action_id: e.action_id, ...e.card });
    if (e.type === "error") errors.current.push(e.message);
  };

  const refresh = async (id: string) => {
    await loadReg(id).catch(() => undefined);
    loadRegs();
    loadNotices();
  };

  const analyze = async () => {
    if (!reg) return;
    const id = reg.reg_id;
    setRunning(true);
    setShowProgress(true);
    setSide("cards");
    setSteps(initSteps(6));
    setMsg(null);
    errors.current = [];
    try {
      await client.regRun(id, handle(newTurn(`分析衝擊 ${id}`)));
      setSteps((s) => s.map(() => "done"));
    } catch (e) {
      setMsg({ kind: "err", text: `分析失敗：${(e as Error).message}` });
    } finally {
      setRunning(false);
      await refresh(id);
      if (errors.current.length) setMsg({ kind: "err", text: errors.current.join("；") });
      window.setTimeout(() => setShowProgress(false), 700);
    }
  };

  const makeNotice = async () => {
    if (!reg) return;
    const id = reg.reg_id;
    setBusy(true);
    setCard(null);
    setMsg(null);
    errors.current = [];
    try {
      await client.notice(id, handle(newTurn(`產生通報單 ${id}`)));
      if (errors.current.length) setMsg({ kind: "err", text: errors.current.join("；") });
    } catch (e) {
      setMsg({ kind: "err", text: `產生通報單失敗：${(e as Error).message}` });
    } finally {
      setBusy(false);
      await refresh(id);
    }
  };

  const decideCard = async (approve: boolean) => {
    if (!reg || !card) return;
    const id = reg.reg_id;
    setBusy(true);
    errors.current = [];
    try {
      await client.action(card.action_id, regRef.current?.session_id ?? "", approve, handle(turns.length ? turns[turns.length - 1].id : newTurn("確認")));
      setCard(null);
      if (errors.current.length) {
        const text = errors.current.join("；");
        setMsg({ kind: "err", text: !signer || /主管|權限|403/.test(text) ? `需要法遵主管確認（${text}）` : text });
      } else {
        setMsg(approve ? { kind: "ok", text: "通報單已發出，各負責單位待辦 +1" } : { kind: "info", text: "已取消" });
      }
    } catch (e) {
      const err = e as CpError;
      if (err.status === 403 || !signer) {
        setCard(null);
        setMsg({ kind: "info", text: "需要法遵主管確認：請法遵主管登入後按「產生通報單」並確認。" });
      } else {
        setMsg({ kind: "err", text: err.message });
      }
    } finally {
      setBusy(false);
      await refresh(id);
    }
  };

  const patch = async (ob: Obligation, body: { coverage?: string; owner_dept?: string; amendment?: Record<string, string> }) => {
    if (!reg) return false;
    setBusy(true);
    try {
      const r = await client.patchOb(reg.reg_id, ob.ob_id, body);
      setReg(r);
      setRegs((prev) => prev.map((x) => (x.reg_id === r.reg_id ? r : x)));
      return true;
    } catch (e) {
      setMsg({ kind: "err", text: (e as Error).message });
      return false;
    } finally {
      setBusy(false);
    }
  };

  const marks: Mark[] = useMemo(
    () => (reg?.obligations ?? []).map((o) => ({ id: o.ob_id, quote: o.quote, page: 0, cls: o.coverage ? COV_CLS[o.coverage] : "cp-mark-info", title: `${o.ob_id} ${o.article}：${o.summary}` })),
    [reg],
  );
  const pick = (id: string) => {
    setActive(id);
    setSide("cards");
    setShowProgress(false);
    setCardScroll((n) => n + 1);
  };
  const regNotices = notices.filter((n) => n.reg_id === reg?.reg_id);
  const stats = reg?.coverage_stats ?? { covered: 0, partial: 0, missing: 0 };
  const canNotice = !!reg && reg.obligations.length > 0 && reg.status === "analyzed";

  return (
    <div className="cp-three">
      <aside className="cp-col cp-left">
        <button className="cp-btn cp-btn-primary cp-new" onClick={() => setShowNew(!showNew)}>＋ 新增法規</button>
        {showNew && <NewRegForm client={client} onDone={(r) => { setShowNew(false); loadRegs(); onSelect(r.reg_id); }} />}
        {error && <p className="cp-msg cp-msg-err">{error}</p>}
        <ul className="cp-list">
          {regs.map((r) => (
            <li key={r.reg_id}>
              <button className={`cp-item${r.reg_id === regId ? " on" : ""}`} onClick={() => onSelect(r.reg_id)}>
                <span className="cp-item-top"><b>{r.reg_id}</b><span className={`cp-src-tag cp-src-tag-${REG_SOURCES.indexOf(r.source)}`}>{r.source}</span><span className="muted">{r.date}</span></span>
                <span className="cp-item-title2">{r.title}</span>
                <span className="cp-item-sub">
                  {r.impact ? <span className={`cp-impact cp-impact-${r.impact}`}>影響{r.impact}</span> : <span className="muted">未分析</span>}
                  {r.status === "noticed" && <span className="cp-status cp-status-signed">已通報</span>}
                </span>
              </button>
            </li>
          ))}
        </ul>
      </aside>

      <section className="cp-col cp-mid">
        {reg ? (
          <>
            <div className="cp-mid-head">
              <div className="cp-doc-title">
                <b>{reg.reg_id}</b> <span className="cp-src-tag">{reg.source}</span> {reg.title}
                <span className="muted">（{reg.date}{reg.is_mock ? "・模擬" : ""}）</span>
                {reg.url && <a className="cp-link" href={reg.url} target="_blank" rel="noreferrer">出處</a>}
              </div>
            </div>
            <div className="cp-actions">
              <button className="cp-btn cp-btn-primary cp-btn-lg" disabled={running || busy || reg.status === "noticed"} onClick={analyze}>
                {running ? "分析中…" : "分析衝擊"}
              </button>
              <button className="cp-btn cp-btn-lg" disabled={!canNotice || running || busy} onClick={makeNotice}
                title={canNotice ? "" : "先「分析衝擊」"}>產生通報單</button>
              {reg.status === "noticed" && <span className="cp-lock">✓ 已發通報單</span>}
            </div>
            {card && (
              <div className="cp-card-confirm">
                <ConfirmCard card={card} busy={busy} onDecide={(ok) => decideCard(ok)} />
                {!signer && <p className="cp-note">確認需要法遵主管身分。</p>}
              </div>
            )}
            {msg && <div className={`cp-msg cp-msg-${msg.kind}`} onClick={() => setMsg(null)}>{msg.text}</div>}
            {reg.summary && <p className="cp-reg-summary">{reg.summary}</p>}
            <div className="cp-mid-body">
              <TextPages pages={[reg.full_text]} marks={marks} focus={focus} active={active} onPick={pick} />
            </div>
            <div className="cp-legend muted">
              <span className="cp-mark cp-mark-block">未涵蓋</span><span className="cp-mark cp-mark-warn">部分</span><span className="cp-mark cp-mark-ok">已涵蓋</span>
              點一下看那條義務
            </div>
          </>
        ) : (
          <p className="muted cp-pad">{regId ? "讀取中…" : "從左邊選一則"}</p>
        )}
      </section>

      <section className="cp-col cp-right">
        {reg && (
          <div className="cp-summary">
            <div className="cp-concl">
              <small>義務</small>
              {reg.obligations.length || "—"}<span className="cp-unit">條</span>
            </div>
            <div className="cp-counts">
              <span className="cp-cov cp-cov-covered">已涵蓋 {stats.covered}</span>
              <span className="cp-cov cp-cov-partial">部分 {stats.partial}</span>
              <span className="cp-cov cp-cov-missing">未涵蓋 {stats.missing}</span>
            </div>
          </div>
        )}
        <nav className="side-tabs cp-tabs">
          <button className={side === "cards" ? "active" : ""} onClick={() => { setSide("cards"); setShowProgress(false); }}>衝擊分析</button>
          <button className={side === "steps" ? "active" : ""} onClick={() => { setSide("steps"); setShowProgress(false); }}>AI 步驟</button>
        </nav>
        <div className="cp-right-body">
          {showProgress ? (
            <Progress title={`分析衝擊 ${reg?.reg_id ?? ""}`} labels={C2_STEPS} steps={steps} />
          ) : !reg ? null : side === "steps" ? (
            <StepsPanel turns={turns} demo={{ llm, cloud: "mock" }} />
          ) : (
            <div className="cp-cards">
              {!reg.obligations.length && <p className="muted cp-pad">{reg.summary || "按「分析衝擊」開始。"}</p>}
              {reg.obligations.map((o) => (
                <ObligationCard key={o.ob_id} o={o} active={active === o.ob_id} busy={busy || running} locked={reg.status === "noticed"}
                  onFocus={() => { setActive(o.ob_id); setFocus((f) => ({ id: o.ob_id, n: (f?.n ?? 0) + 1 })); }}
                  onPatch={(b) => patch(o, b)} onBasis={(id) => client.passage(id).then(setCitation)} />
              ))}
              {reg.affected_products.length > 0 && (
                <div className="cp-block">
                  <h4>受影響商品（{reg.affected_products.length}）</h4>
                  <ul className="cp-plain">
                    {reg.affected_products.map((p) => (
                      <li key={p.product_id}><b>{p.product_id}</b> {p.name} <span className="muted">{p.reason}</span></li>
                    ))}
                  </ul>
                </div>
              )}
              {regNotices.map((n) => (
                <div key={n.notice_id} className="cp-block cp-notice">
                  <h4>通報單 {n.notice_id}</h4>
                  <ul className="cp-plain">
                    {n.items.map((it) => (
                      <li key={it.dept}><b>{it.dept}</b> 期限 {it.due}<span className="muted">（{it.ob_ids.join("、")}）</span></li>
                    ))}
                  </ul>
                  <p className="muted">核決：{n.signed_by || "—"}</p>
                </div>
              ))}
            </div>
          )}
          {citation && <CitationDrawer citation={citation} onClose={() => setCitation(null)} onOpenDoc={onOpenKb} />}
        </div>
      </section>

      {!askOpen && reg && <button className="cp-ask-fab" onClick={() => setAskOpen(true)}>問 AI</button>}
      {askOpen && reg && (
        <AskDrawer
          context={reg.reg_id}
          sessionId={reg.session_id}
          samples={["這條義務為什麼算未涵蓋？", "幫我把修訂建議寫得精簡一點", "哪些單位要動？"]}
          emptyHint="這則法規還沒分析過，先按「分析衝擊」。"
          run={async (message, on) => {
            const h = handle(newTurn(message));
            try {
              await client.chat(reg.session_id, message, (e) => { h(e); on(e); });
            } finally {
              refresh(reg.reg_id);
            }
          }}
          onClose={() => setAskOpen(false)}
          onOpenCitation={setCitation}
        />
      )}
    </div>
  );
}

function ObligationCard({ o, active, busy, locked, onFocus, onPatch, onBasis }: {
  o: Obligation;
  active: boolean;
  busy: boolean;
  locked: boolean;
  onFocus: () => void;
  onPatch: (body: { coverage?: string; owner_dept?: string; amendment?: Record<string, string> }) => Promise<boolean>;
  onBasis: (id: string) => void;
}) {
  const [open, setOpen] = useState<"" | "cov" | "dept" | "text">("");
  const [proposed, setProposed] = useState(o.amendment.proposed ?? "");
  const [added, setAdded] = useState(o.amendment.added ?? "");
  const [showQuote, setShowQuote] = useState(false);
  const off = busy || locked;
  const save = async (b: Parameters<typeof onPatch>[0]) => {
    if (await onPatch(b)) setOpen("");
  };
  const a = o.amendment;
  return (
    <article id={`cp-ob-${o.ob_id}`} className={`cp-card cp-ob-${o.coverage ?? "none"}${active ? " cp-card-active" : ""}`}>
      <header className="cp-card-head" onClick={onFocus}>
        <span className={`cp-cov cp-cov-${o.coverage ?? "none"}`}>{o.coverage ? COVERAGE[o.coverage] : "比對中"}</span>
        <b className="cp-card-title">{o.ob_id}　{o.summary}</b>
        <span className="muted">{o.article}</span>
      </header>
      <div className="cp-ob-line">
        <span className="muted">本行</span>
        {o.policy_refs.length ? o.policy_refs.map((p) => <button key={p} className="cite" onClick={() => onBasis(p)}>{p}</button>) : <span className="muted">—</span>}
        <span className="cp-ob-owner">負責：<b>{o.owner_dept || "—"}</b></span>
        {o.edited_by_human && <span className="cp-src">人工改過</span>}
      </div>
      {o.reason && <p className="cp-one">{o.reason}</p>}
      {(a.original || a.proposed || a.added) && (
        <div className="cp-amend">
          {a.original && <div className="cp-del">{a.original}</div>}
          {a.proposed && <div className="cp-ins">{a.proposed}</div>}
          {a.added && <div className="cp-ins">＋ {a.added}</div>}
        </div>
      )}
      {showQuote && <p className="cp-detail">原文（{o.article}）：「{o.quote}」</p>}
      {open === "cov" && (
        <div className="cp-seg cp-inline-form">
          {(["covered", "partial", "missing"] as Coverage[]).map((c) => (
            <button key={c} className={o.coverage === c ? "on" : ""} disabled={off} onClick={() => save({ coverage: c })}>{COVERAGE[c]}</button>
          ))}
        </div>
      )}
      {open === "dept" && (
        <div className="cp-inline-form">
          <select defaultValue={o.owner_dept} disabled={off} onChange={(e) => save({ owner_dept: e.target.value })}>
            {!DEPTS.includes(o.owner_dept) && <option value={o.owner_dept}>{o.owner_dept || "（未指定）"}</option>}
            {DEPTS.map((d) => <option key={d}>{d}</option>)}
          </select>
        </div>
      )}
      {open === "text" && (
        <div className="cp-inline-form">
          <textarea rows={2} value={proposed} placeholder="建議條文（修改原條文）" onChange={(e) => setProposed(e.target.value)} />
          <textarea rows={2} value={added} placeholder="新增條文" onChange={(e) => setAdded(e.target.value)} />
          <div className="cp-row">
            <button className="cp-btn" onClick={() => setOpen("")}>取消</button>
            <button className="cp-btn cp-btn-primary" disabled={off} onClick={() => save({ amendment: { ...(a.original ? { original: a.original } : {}), proposed, added } })}>存檔</button>
          </div>
        </div>
      )}
      <footer className="cp-card-actions">
        <button className="cp-btn" disabled={off || !o.coverage} onClick={() => setOpen(open === "cov" ? "" : "cov")}>改狀態</button>
        <button className="cp-btn" disabled={off} onClick={() => setOpen(open === "dept" ? "" : "dept")}>改負責單位</button>
        <button className="cp-btn" disabled={off} onClick={() => setOpen(open === "text" ? "" : "text")}>改修訂文字</button>
        <button className="cp-btn cp-btn-ghost" onClick={() => { setShowQuote(!showQuote); onFocus(); }}>看原文</button>
      </footer>
    </article>
  );
}

function NewRegForm({ client, onDone }: { client: CpClient; onDone: (r: RegUpdate) => void }) {
  const [mode, setMode] = useState<"text" | "file">("text");
  const [source, setSource] = useState(REG_SOURCES[0]);
  const [title, setTitle] = useState("");
  const [date, setDate] = useState("");
  const [text, setText] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const send = async () => {
    setBusy(true);
    setErr("");
    try {
      const name = title.trim() || file?.name.replace(/\.[^.]+$/, "") || text.trim().slice(0, 20);
      const body = { source, title: name, ...(date ? { date } : {}) };
      const r = mode === "file" && file
        ? await client.addReg({ ...body, file_id: (await client.upload(file)).file_id })
        : await client.addReg({ ...body, full_text: text.trim() });
      onDone(r);
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="cp-form">
      <div className="cp-seg">
        <button className={mode === "text" ? "on" : ""} onClick={() => setMode("text")}>貼全文</button>
        <button className={mode === "file" ? "on" : ""} onClick={() => setMode("file")}>上傳 PDF</button>
      </div>
      {mode === "file" ? (
        <input type="file" accept=".pdf" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
      ) : (
        <textarea rows={4} value={text} placeholder="貼上法規、函令或草案全文" onChange={(e) => setText(e.target.value)} />
      )}
      <input value={title} placeholder="標題（可留空）" onChange={(e) => setTitle(e.target.value)} />
      <label>來源
        <select value={source} onChange={(e) => setSource(e.target.value)}>{REG_SOURCES.map((s) => <option key={s}>{s}</option>)}</select>
      </label>
      <label>日期 <input type="date" value={date} onChange={(e) => setDate(e.target.value)} /></label>
      {err && <p className="cp-msg cp-msg-err">{err}</p>}
      <button className="cp-btn cp-btn-primary" disabled={busy || (mode === "file" ? !file : !text.trim())} onClick={send}>{busy ? "送出中…" : "新增"}</button>
    </div>
  );
}
