import { useEffect, useRef, useState } from "react";
import { Header } from "../App";
import { call, wan } from "../api";
import type { Confirm, Form, Light, RmCase, RmRow } from "../types";
import { ChatLog, Code, Composer, Dot, Fold, Sheet, Sources, Status, useAct, useUi } from "../ui";

type Tab = "over" | "report" | "guarantee" | "msg" | "audit";
interface Dir { stages: { key: string; label: string }[]; cases: RmRow[]; rm_name: string }

export default function Rm({ caseId }: { caseId?: string }) {
  const ui = useUi();
  const act = useAct();
  const [dir, setDir] = useState<Dir | null>(null);
  const [c, set] = useState<RmCase | null>(null);
  const [tab, setTab] = useState<Tab>("over");
  const [ret, setRet] = useState(false);
  const [busy, setBusy] = useState(false);
  const cur = useRef(caseId);
  cur.current = caseId;

  useEffect(() => {
    let live = true;
    const load = (first = false) => {
      if (document.hidden && !first) return;
      call<Dir>("/rm/cases").then((d) => live && setDir(d)).catch((e) => first && ui.fail(e));
      if (caseId) call<RmCase>(`/rm/cases/${caseId}`).then((d) => live && set(d)).catch((e) => first && ui.fail(e));
    };
    set(null); setTab("over"); setRet(false);
    load(true);
    const t = setInterval(load, 2000);
    return () => { live = false; clearInterval(t); };
    // eslint-disable-next-line
  }, [caseId]);

  const base = `/rm/cases/${caseId}`;
  const done = (r: { state: RmCase }) => { if (r.state.case_id === cur.current) set(r.state); call<Dir>("/rm/cases").then(setDir).catch(() => {}); };
  const chat = async (text: string) => {
    if (!c) return;
    setBusy(true);
    set({ ...c, chat: [...c.chat, { id: -1, who: "user", text, at: "" }] });
    try {
      const r = await call<{ state: RmCase; view: string | null; confirm: Confirm | null }>(`${base}/chat`, { text });
      done(r);
      if (r.view === "report") setTab("report");
      if (r.confirm) { const k = r.confirm; ui.confirm(k, async () => done(await call<{ state: RmCase }>(`${base}/${k.action}`, { ...k.params, confirm: true }))); }
    } catch (e) { ui.fail(e); }
    setBusy(false);
  };

  return (
    <div className="app">
      <Header rm><span className="who">{dir?.rm_name}</span></Header>
      <main className="rm">
        <aside className="pane dir">{dir && <Directory d={dir} cur={caseId} />}</aside>
        {!c ? <section className="pane work"><div className="empty">{caseId ? "" : "選一個案件"}</div></section> : <>
          <section className="pane work">
            <div className="casehead">
              <div className="grow">
                <div className="row"><h2>{c.company}</h2><span className="stage">{c.stage_label}</span>{c.ready && <Lights n={c.lights} />}</div>
                <div className="sub">{c.case_id}　{wan(c.amount)}・{c.months} 個月　{c.product && <>{c.product.name} <Code c={c.product.code} /></>}</div>
              </div>
              {c.can_decide && <><button className="btn" onClick={() => setRet(true)}>退回補件</button>
                <button className="btn primary" onClick={() => act(`${base}/review`, {}, done)}>核准送審</button></>}
              {c.notice && !c.can_decide && <button className="btn" onClick={() => ui.openForm(`/cases/${c.case_id}/notice`)}>補件通知書</button>}
            </div>
            <nav className="tabs">
              {([["over", "總覽"], ["report", "徵信報告"], ...(c.guarantee ? [["guarantee", "信保申請書"]] : []), ["msg", "訊息"], ["audit", "紀錄"]] as [Tab, string][]).map(([k, l]) =>
                <button key={k} className={tab === k ? "on" : ""} disabled={k === "report" && !c.ready} onClick={() => setTab(k)}>{l}{k === "msg" && c.thread.length > 0 && <b>{c.thread.length}</b>}</button>)}
            </nav>
            <div className="scroll">
              {tab === "over" && <Overview c={c} />}
              {tab === "report" && <Doc path={`${base}/report`} c={c} save={(t) => act(`${base}/opinion`, { text: t }, done)} />}
              {tab === "guarantee" && <Doc path={`${base}/guarantee`} c={c} />}
              {tab === "msg" && <div className="thread"><ChatLog list={c.thread} me="rm" names={{ owner: c.company, agent: "AI 助理" }} caseId={c.case_id} />
                <Composer placeholder={`留言給${c.company}`} onSend={(t) => act(`${base}/message`, { text: t }, done)} /></div>}
              {tab === "audit" && <table className="tbl"><thead><tr><th>時間</th><th>誰</th><th>做了什麼</th><th>依據</th></tr></thead>
                <tbody>{c.audit.map((a) => <tr key={a.id}><td className="nw">{a.at}</td><td className="nw">{a.actor}</td><td>{a.action}</td><td>{a.basis}</td></tr>)}</tbody></table>}
            </div>
          </section>
          <section className="pane chat">
            <ChatLog list={c.chat} me="user" names={{}} caseId={c.case_id} extra={busy ? <div className="msg agent"><div className="bub dots"><i /><i /><i /></div></div> :
              c.chat.length === 0 && <div className="opts left">{["待確認問題有哪些", "請他補 401 和他行存摺", "財報和 401 有差異怎麼處理"].map((t) => <button key={t} className="btn sm" onClick={() => chat(t)}>{t}</button>)}</div>} />
            <Composer placeholder="問 AI 助理" busy={busy} onSend={chat} />
          </section>
          {ret && <ReturnModal c={c} onClose={() => setRet(false)} send={(codes, note) => act(`${base}/return`, { codes, note }, (r) => { done(r); setRet(false); })} />}
        </>}
      </main>
    </div>
  );
}

const Lights = ({ n }: { n: Record<Light, number> }) => <span className="lc">{(["red", "yellow", "green"] as Light[]).map((l) => n[l] > 0 && <span key={l}><Dot l={l} />{n[l]}</span>)}</span>;

function Directory({ d, cur }: { d: Dir; cur?: string }) {
  return <>{d.stages.map((st) => {
    const list = d.cases.filter((x) => x.stage === st.key);
    if (!list.length) return null;
    const inds = [...new Set(list.map((x) => x.industry))];
    const here = list.some((x) => x.case_id === cur);
    return (
      <Fold key={st.key + (here ? "1" : "")} open={st.key === "rm_review" || here} label={<>{st.label}<em>{list.length}</em></>}>
        {inds.map((ind) => {
          const l2 = list.filter((x) => x.industry === ind);
          return (
            <Fold key={ind} open label={<>{ind}<em>{l2.length}</em></>}>
              {l2.map((x) => (
                <a key={x.case_id} href={`#/rm/case/${x.case_id}`} className={`citem ${x.case_id === cur ? "on" : ""}`}>
                  <div className="row"><b>{x.company}</b>{x.handoff && <span className="call">找真人</span>}</div>
                  <div className="row"><span className="sub">{wan(x.amount)}</span>{x.product_code && <Code c={x.product_code} />}<span className="grow" />{x.lights && <Lights n={x.lights} />}</div>
                </a>))}
            </Fold>);
        })}
      </Fold>);
  })}</>;
}

function Overview({ c }: { c: RmCase }) {
  return (
    <div className="over">
      {c.ready && <><div className="card"><h3>待確認問題</h3>
        {c.questions.length === 0 && <div className="sub">沒有</div>}
        {c.questions.map((q, i) => <div key={i} className="q"><Dot l={q.light} /><div className="grow"><b>{q.text}</b>
          {q.answer && <div className="ans">{q.answer}</div>}<Fold>{q.why}<Sources list={q.sources} caseId={c.case_id} /></Fold></div></div>)}
      </div>
      <div className="card"><h3>交叉比對</h3>
        <table className="tbl"><tbody>{c.crossval.map((x) => <tr key={x.title}><td><Dot l={x.light} /></td><td>{x.title}</td><td>{x.a}</td><td>{x.b}</td><td className="nw num">{x.diff}</td></tr>)}</tbody></table>
      </div>
      <div className="card"><h3>5P</h3>
        {c.fivep.map((p) => <div key={p.key} className="p5"><Dot l={p.light} /><div className="grow"><div className="row"><b>{p.label}</b><span className="grow" /><b>{p.score}</b></div>
          <Fold>{p.items.map((i) => <div key={i.key} className="pi"><span>{i.label}</span><span className="grow">{i.reason}</span><b>{i.points}／{i.max}</b></div>)}
            <Sources list={p.items.map((i) => i.source)} caseId={c.case_id} /></Fold></div></div>)}
      </div>
      </>}
      <div className="two">
        <div className="card"><h3>基本資料</h3><dl className="kv">{c.basics.map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}</dl></div>
        <div>
          {c.checklist && <div className="card"><h3>文件 {c.checklist.received}／{c.checklist.total}</h3>
            {c.checklist.items.map((i) => <div key={i.code} className="doc tight"><Status s={i.status} /><span className="grow">{i.name}{i.lack && i.status === "expired" ? `（缺 ${i.lack}）` : ""}</span><Code c={i.code} caseId={c.case_id} /></div>)}</div>}
          {c.need.length > 0 && <div className="card"><h3>額度試算</h3><dl className="kv">{c.need.map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}</dl></div>}
          {c.todos.length > 0 && <div className="card"><h3>補件</h3>{c.todos.map((t) => <div key={t.id} className="doc tight"><Status s={t.done ? "received" : "missing"} /><div className="grow">{t.rm_title}{t.done && <div className="sub">{t.kind !== "doc" ? t.reply : t.file}</div>}</div></div>)}</div>}
        </div>
      </div>
    </div>
  );
}

function Doc({ path, c, save }: { path: string; c: RmCase; save?: (t: string) => void }) {
  const ui = useUi();
  const [f, set] = useState<Form | null>(null);
  const [op, setOp] = useState(c.opinion);
  const key = `${path}|${c.stage}|${c.todos.filter((t) => t.done).length}`;
  useEffect(() => { call<Form>(path).then(set).catch(ui.fail); /* eslint-disable-next-line */ }, [key]);
  if (!f) return null;
  return (
    <>
      <div className="row end"><button className="btn sm" onClick={() => window.print()}>列印／存 PDF</button></div>
      <Sheet f={f} opinion={save && c.can_decide ? <textarea className="blank" aria-label="授信意見" value={op} maxLength={2000} onChange={(e) => setOp(e.target.value)} onBlur={() => op !== c.opinion && save(op)} /> : undefined} />
    </>
  );
}

interface Item { code: string; name: string; group: string; checked: boolean; status: string; why: string }
function ReturnModal({ c, onClose, send }: { c: RmCase; onClose: () => void; send: (codes: string[], note: string) => void }) {
  const ui = useUi();
  const [list, set] = useState<Item[]>([]);
  const [note, setNote] = useState("");
  useEffect(() => { call<Item[]>(`/rm/cases/${c.case_id}/return_items`).then(set).catch(ui.fail); /* eslint-disable-next-line */ }, [c.case_id]);
  const picked = list.filter((x) => x.checked).map((x) => x.code);
  return (
    <div className="scrim center under"><div className="modal wide" role="dialog" aria-modal="true">
      <h3>退回補件</h3>
      <div className="pick">{["AI 建議", "應備文件", "其他資料"].map((g) => {
        const l = list.filter((x) => x.group === g);
        return l.length > 0 && <Fold key={g} open={g !== "其他資料"} label={<>{g}<em>{l.filter((x) => x.checked).length}／{l.length}</em></>}>
          {l.map((x) => <label key={x.code}><input type="checkbox" checked={x.checked} onChange={() => set(list.map((y) => (y.code === x.code ? { ...y, checked: !y.checked } : y)))} />
            <span>{x.name}{x.why && <small>{x.why}</small>}</span>{x.group === "應備文件" && <Code c={x.code} caseId={c.case_id} />}</label>)}</Fold>;
      })}</div>
      <input value={note} maxLength={200} placeholder="給企業主的一句話（可不填）" onChange={(e) => setNote(e.target.value)} />
      <div className="row end"><button className="btn" onClick={onClose}>取消</button><button className="btn primary" disabled={!picked.length} onClick={() => send(picked, note)}>退回 {picked.length} 項</button></div>
    </div></div>
  );
}
