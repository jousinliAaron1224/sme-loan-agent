import { useEffect, useRef, useState } from "react";
import { Header } from "../App";
import { call, ntd, range, wan } from "../api";
import type { Confirm, CustomerState, DocItem, Estimate, Recommend, Todo } from "../types";
import { ChatLog, Code, Composer, Dot, Fold, Sources, Status, Txt, useAct, useUi } from "../ui";

type Tab = "plans" | "docs" | "check" | "progress";
const TABS: [Tab, string][] = [["plans", "方案"], ["docs", "文件"], ["check", "體檢"], ["progress", "進度"]];
const tabOf = (stage: string): Tab => (stage === "consult" ? "plans" : stage === "prepare" ? "docs" : "progress");

export default function Customer({ caseId }: { caseId?: string }) {
  const ui = useUi();
  const act = useAct();
  const [s, set] = useState<CustomerState | null>(null);
  const [tab, setTab] = useState<Tab>("plans");
  const [busy, setBusy] = useState(false);
  const [toRm, setToRm] = useState(false);
  const stage = useRef("");

  const apply = (n: CustomerState) => {
    if (stage.current !== n.stage) setTab(tabOf(n.stage));
    if (stage.current && stage.current !== "consult" && n.stage === "consult") setToRm(false);
    stage.current = n.stage;
    set(n);
  };
  const url = caseId ? `/customer/${caseId}` : "/customer";
  useEffect(() => {
    let live = true;
    const load = () => { if (!document.hidden) call<CustomerState>(url).then((n) => live && apply(n)).catch(() => {}); };
    call<CustomerState>(url).then((n) => live && apply(n)).catch(ui.fail);
    const t = setInterval(load, 2000);
    return () => { live = false; clearInterval(t); };
    // eslint-disable-next-line
  }, [url]);
  if (!s) return <Header />;

  const base = `/customer/${s.case_id}`;
  const go = (action: string, body: Record<string, unknown> = {}, then?: Tab) =>
    act(`${base}/${action}`, body, (r) => { apply(r.state); if (then) setTab(then); });
  const chat = async (text: string) => {
    if (toRm) return go("message", { text });
    setBusy(true);
    set({ ...s, chat: [...s.chat, { id: -1, who: "owner", text, at: "" }] });
    try {
      const r = await call<{ state: CustomerState; view: Tab | null; confirm: Confirm | null }>(`${base}/chat`, { text });
      apply(r.state);
      if (r.view) setTab(r.view);
      if (r.confirm) { const c = r.confirm; ui.confirm(c, async () => apply((await call<{ state: CustomerState }>(`${base}/${c.action}`, { ...c.params, confirm: true })).state)); }
    } catch (e) { ui.fail(e); call<CustomerState>(url).then(apply).catch(() => {}); }
    setBusy(false);
  };
  const left = s.todos.filter((t) => !t.done).length;
  const enabled: Record<Tab, boolean> = { plans: true, docs: !!s.checklist, check: !!s.checklist, progress: s.stage !== "consult" };

  return (
    <div className="app">
      <Header><button className="btn line" onClick={() => go("handoff")}>找真人行員</button></Header>
      <ol className="bar">{s.bar.map((b) => <li key={b.key} className={b.state} aria-current={b.state === "now" ? "step" : undefined}><i />{b.label}</li>)}</ol>
      <main className="cust">
        <section className="pane chat">
          <ChatLog list={s.chat} me="owner" names={{ agent: "AI 申貸助理", rm: s.rm_name }} caseId={s.case_id}
            extra={busy ? <div className="msg agent"><div className="bub dots"><i /><i /><i /></div></div> :
              s.question && <div className="opts">{s.question.options.map((o) => (
                <button key={o.label} className="btn" onClick={() => go("answer", { key: s.question!.key, value: o.value })}>{o.label}</button>))}</div>} />
          <Composer placeholder={toRm ? `留言給${s.rm_name}` : s.question ? "也可以直接打字回答" : "有問題直接問"} busy={busy} onSend={chat}>
            {s.handoff && <select aria-label="對象" value={toRm ? "rm" : "ai"} onChange={(e) => setToRm(e.target.value === "rm")}><option value="ai">AI 助理</option><option value="rm">{s.rm_name}</option></select>}
          </Composer>
        </section>
        <section className="pane work">
          <nav className="tabs">{TABS.map(([k, l]) => (
            <button key={k} className={tab === k ? "on" : ""} disabled={!enabled[k]} onClick={() => setTab(k)}>{l}
              {k === "docs" && s.checklist && !s.checklist.complete && <b>{s.checklist.missing + s.checklist.expired}</b>}
              {k === "progress" && left > 0 && <b>{left}</b>}</button>))}
          </nav>
          <div className="scroll">
            {tab === "plans" && <Plans s={s} go={go} />}
            {tab === "docs" && s.checklist && <Docs s={s} go={go} next={() => setTab("check")} />}
            {tab === "check" && s.checklist && <Check s={s} go={go} toPlans={() => setTab("plans")} toDocs={() => setTab("docs")} />}
            {tab === "progress" && <Progress s={s} go={go} />}
          </div>
        </section>
      </main>
    </div>
  );
}
type Go = (action: string, body?: Record<string, unknown>, then?: Tab) => Promise<void>;

// ---------- 方案 ----------
function Plans({ s, go }: { s: CustomerState; go: Go }) {
  if (s.product && s.terms) return <Chosen s={s} go={go} />;
  if (!s.recommend.length) return (
    <div className="facts">{["purpose", "amount", "industry", "years", "collateral"].map((k, i) => {
      const a = s.answers.find((x) => x.key === k);
      return <div key={k} className={a ? "fact on" : "fact"}><span>{["用途", "金額", "產業", "成立", "擔保品"][i]}</span><b>{a?.label ?? ""}</b></div>;
    })}{s.answers.length > 0 && <button className="link" onClick={() => go("restart")}>重新回答</button>}</div>
  );
  return <div className="cards">{s.recommend.map((p) => <Plan key={p.code} p={p} pick={() => go("select", { code: p.code })} />)}
    <button className="link" onClick={() => go("restart")}>重新回答</button></div>;
}

function Plan({ p, pick }: { p: Recommend; pick: () => void }) {
  const e = p.estimate;
  return (
    <article className="card">
      <div className="row"><h3>{p.name}</h3><Code c={p.code} /></div>
      <p>{p.plain_summary}</p>
      <dl className="nums">
        <div><dt>最高額度</dt><dd>{wan(p.amount_max)}</dd></div>
        <div><dt>年利率</dt><dd>{p.rate_range[0]}–{p.rate_range[1]}%</dd></div>
        <div><dt>信保</dt><dd>{p.guarantee_required ? `${p.guarantee_ratio * 10} 成` : "不需要"}</dd></div>
        <div><dt>月付（{e.months} 個月）</dt><dd>{range(e.monthly_range)} 元</dd></div>
      </dl>
      <div className="row"><span className="cond">{p.conditions.map((c) => <i key={c}>{c}</i>)}</span><button className="btn primary" onClick={pick}>選這個</button></div>
      <Fold label="為什麼適合你"><ul>{p.why.map((w) => <li key={w}>{w}</li>)}</ul></Fold>
    </article>
  );
}

function Chosen({ s, go }: { s: CustomerState; go: Go }) {
  const ui = useUi();
  const p = s.product!;
  const [amt, setAmt] = useState(String(s.amount / 10000));
  const [mon, setMon] = useState(s.months);
  const [est, setEst] = useState<Estimate>(s.terms!);
  useEffect(() => { setAmt(String(s.amount / 10000)); setMon(s.months); setEst(s.terms!); /* eslint-disable-next-line */ }, [s.amount, s.months]);
  const amount = Math.round(Number(amt) * 10000);
  const valid = Number.isFinite(amount) && amount > 0 && amount <= p.amount_max;
  useEffect(() => {
    if (!valid) return;
    const t = setTimeout(() => call<Estimate>(`/customer/${s.case_id}/estimate?code=${p.code}&amount=${amount}&months=${mon}`).then(setEst).catch(ui.fail), 250);
    return () => clearTimeout(t);
    // eslint-disable-next-line
  }, [amount, mon, valid]);
  const changed = amount !== s.amount || mon !== s.months;
  const opts = [...new Set([12, 24, 36, 48, 60, 84, s.months])].filter((m) => m <= p.tenor_months_max).sort((a, b) => a - b);
  return (
    <article className="card">
      <div className="row"><h3>{p.name}</h3><Code c={p.code} /></div>
      <div className="form">
        <label>金額（萬）<input type="number" min={1} max={p.amount_max / 10000} value={amt} disabled={!s.editable} aria-invalid={!valid} onChange={(e) => setAmt(e.target.value)} /></label>
        <label>期數<select value={mon} disabled={!s.editable} onChange={(e) => setMon(+e.target.value)}>{opts.map((m) => <option key={m} value={m}>{m} 個月</option>)}</select></label>
      </div>
      {!valid && <div className="bad">最高 {wan(p.amount_max)}</div>}
      <dl className="nums big">
        <div><dt>月付金</dt><dd>{range(est.monthly_range)} 元</dd></div>
        <div><dt>總成本</dt><dd>{range(est.total_cost_range)} 元</dd></div>
        {est.guarantee_ratio > 0 && <><div><dt>保證成數</dt><dd>{est.guarantee_ratio * 10} 成</dd></div>
          <div><dt>保證手續費</dt><dd>{range(est.fee_range)} 元</dd></div></>}
      </dl>
      <div className="row">
        <Fold label="怎麼算"><ul>
          <li>月付金：本息平均攤還，年利率 {est.rate_range[0]}%–{est.rate_range[1]}%</li>
          {est.guarantee_ratio > 0 && <li>保證手續費：{wan(est.amount)} × {est.guarantee_ratio * 10} 成 × 年費率 {+(p.guarantee.fee_rate_range[0] * 100).toFixed(2)}%–{+(p.guarantee.fee_rate_range[1] * 100).toFixed(2)}% × {+(est.months / 12).toFixed(1)} 年</li>}
          <li>總成本：利息 {range(est.interest_range)}{est.guarantee_ratio > 0 && " ＋ 保證手續費"}</li>
        </ul></Fold>
        {s.editable && changed && <button className="btn primary" disabled={!valid} onClick={() => go("terms", { amount, months: mon })}>套用</button>}
        {s.stage === "prepare" && !changed && <button className="link" onClick={() => go("restart")}>重新選方案</button>}
      </div>
    </article>
  );
}

// ---------- 文件 ----------
function Docs({ s, go, next }: { s: CustomerState; go: Go; next: () => void }) {
  const c = s.checklist!;
  const groups = ["記帳士或會計師", "公司自備", "銀行表格"].map((g) => [g, c.items.filter((i) => i.group === g)] as const).filter(([, l]) => l.length);
  const fresh = !c.items.some((i) => i.file);
  return (
    <>
      <div className="row sum"><b className="count">{c.received}<small>／{c.total}</small></b>
        <span className="meter"><i style={{ width: `${(c.received / c.total) * 100}%` }} /></span>
        {s.editable && fresh && <button className="btn primary" onClick={() => go("load")}>載入我的檔案</button>}
        {s.editable && s.stage === "prepare" && c.complete && <button className="btn primary" onClick={next}>送件前體檢</button>}
      </div>
      {groups.map(([g, list]) => <DocGroup key={g} name={g} list={list} s={s} go={go} />)}
    </>
  );
}
function DocGroup({ name, list, s, go }: { name: string; list: readonly DocItem[]; s: CustomerState; go: Go }) {
  const ui = useUi();
  const done = list.filter((i) => i.status === "received").length;
  return (
    <Fold open label={<>{name}<em>{done}／{list.length}</em></>}>
      {list.map((i) => (
        <div key={i.code} className="doc">
          <Status s={i.status} label={i.prefill && i.status === "missing" ? "已填" : undefined} />
          <div className="grow"><b>{i.plain_name}</b> <Code c={i.code} caseId={s.case_id} />
            <div className="sub">{i.status === "received" ? i.file : i.status === "expired" ? i.todo : i.prefill ? "" : i.where}</div></div>
          {i.prefill && <button className="btn sm" onClick={() => ui.openForm(`/cases/${s.case_id}/forms/${i.code}`)}>看表單</button>}
          {s.editable && i.status !== "received" && (i.prefill
            ? <button className="btn sm primary" onClick={() => go("load", { code: i.code })}>確認</button>
            : <button className="btn sm primary" onClick={() => go("load", { code: i.code })}>載入</button>)}
        </div>
      ))}
    </Fold>
  );
}

// ---------- 體檢 ----------
function Check({ s, go, toPlans, toDocs }: { s: CustomerState; go: Go; toPlans: () => void; toDocs: () => void }) {
  const k = s.check;
  if (!k) return <div className="empty"><button className="btn primary lg" onClick={() => go("check")}>同意查詢聯徵並開始體檢</button></div>;
  const max = Math.max(...k.flows.map((f) => f.value));
  return (
    <>
      <div className="card">
        <div className="row"><h3><Dot l={k.flow_light} /> {k.year} 年三個數字對不對得起來</h3></div>
        {k.flows.map((f) => (
          <div key={f.label} className="flow"><span>{f.label}{f.doc && <> <Code c={f.doc} caseId={s.case_id} /></>}</span>
            <div><i style={{ width: `${(f.value / max) * 100}%` }} /></div><b>{wan(f.value)}</b></div>))}
      </div>
      <div className="lights">{k.lights.map((l) => (
        <div key={l.key} className="light"><div className="row"><Dot l={l.light} /><b>{l.label}</b></div>
          <Fold><ul>{l.reasons.map((r) => <li key={r}>{r}</li>)}</ul><Sources list={l.sources} caseId={s.case_id} /></Fold></div>))}</div>
      {k.issues.map((i) => (
        <div key={i.key} className={`issue ${i.light}`}><Dot l={i.light} /><div className="grow"><b>{i.title}</b><div>{i.advice}</div>
          <Fold>{i.why}<Sources list={i.sources} caseId={s.case_id} /></Fold></div>
          {i.key === "cap" && s.editable && <button className="btn sm" onClick={toPlans}>調整金額</button>}</div>))}
      {s.stage === "prepare" && <div className="row end foot">{s.checklist!.complete
        ? <button className="btn primary lg" onClick={() => go("submit")}>送出給行員</button>
        : <button className="btn primary lg" onClick={toDocs}>還差 {s.checklist!.missing + s.checklist!.expired} 份文件</button>}</div>}
    </>
  );
}

// ---------- 進度 ----------
function Progress({ s, go }: { s: CustomerState; go: Go }) {
  const ui = useUi();
  const left = s.todos.filter((t) => !t.done);
  return (
    <>
      <div className="card row"><h3>{s.stage_label}</h3>{s.notice && <button className="btn sm" onClick={() => ui.openForm(`/cases/${s.case_id}/notice`)}>補件通知書</button>}</div>
      {s.todos.map((t) => <TodoRow key={t.id} t={t} go={go} />)}
      {s.todos.length > 0 && <div className="row end foot"><button className="btn primary lg" disabled={left.length > 0} onClick={() => go("submit")}>補件送回行員</button></div>}
      {s.product && <div className="card"><dl className="kv">
        <dt>方案</dt><dd>{s.product.name} <Code c={s.product.code} /></dd>
        <dt>金額</dt><dd>{wan(s.amount)}・{s.months} 個月</dd>
        {s.terms && <><dt>月付金</dt><dd>{range(s.terms.monthly_range, ntd)} 元</dd></>}
        <dt>承辦</dt><dd>{s.rm_name}</dd></dl></div>}
    </>
  );
}
function TodoRow({ t, go }: { t: Todo; go: Go }) {
  const [v, set] = useState("");
  return (
    <div className={`todo ${t.done ? "done" : ""}`}>
      <span className="tick">{t.done ? "✓" : ""}</span>
      <div className="grow"><b><Txt t={t.title} /></b>
        <div className="sub">{t.done ? (t.kind !== "doc" ? t.reply : t.file) : t.kind === "doc" ? t.where : null}</div>
        {!t.done && t.kind !== "doc" && <>
          {t.choices.length > 0 && <div className="opts left">{t.choices.map((c) => <button key={c} className="btn sm" onClick={() => set(v ? `${v}，${c}` : c)}>{c}</button>)}</div>}
          <div className="row"><input className={t.kind === "amount" ? "" : "grow"} type={t.kind === "amount" ? "number" : "text"} min={1} placeholder={t.kind === "amount" ? "萬" : ""} value={v} maxLength={500} aria-label={t.title} onChange={(e) => set(e.target.value)} />
            <button className="btn sm primary" disabled={!v.trim()} onClick={() => go("todo", { id: t.id, text: v })}>{t.kind === "amount" ? "調整" : "回覆"}</button></div></>}
      </div>
      {!t.done && t.kind === "doc" && <button className="btn sm primary" onClick={() => go("todo", { id: t.id })}>載入</button>}
    </div>
  );
}
