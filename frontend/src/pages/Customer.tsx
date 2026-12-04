import { useEffect, useRef, useState } from "react";
import { call } from "../api";
import { EvidenceProvider, FactsProvider } from "../components/Evidence";
import Panels, { type Send } from "../components/Panels";
import Progress from "../components/Progress";
import type { Confirm, Focus, State } from "../types";
import { ChatLog, Composer, useAct, useUi } from "../ui";

export default function Customer() {
  const ui = useUi();
  const act = useAct();
  const [s, set] = useState<State | null>(null);
  const [busy, setBusy] = useState(false);
  const [focus, setFocus] = useState<Focus | null>(null);
  const [call_, setCall] = useState(false);
  const inflight = useRef(0);

  const apply = (n: State) => {
    set(n);
    if (n.focus) setFocus(n.focus);
    if (n.open_callback) setCall(true);
  };
  useEffect(() => {
    let live = true;
    const load = (first = false) => {
      if ((document.hidden || inflight.current) && !first) return;
      call<State>("/customer").then((n) => { if (live && !inflight.current) set(n); }).catch((e) => first && ui.fail(e));
    };
    load(true);
    const t = setInterval(load, 1000);
    return () => { live = false; clearInterval(t); };
    // eslint-disable-next-line
  }, []);
  useEffect(() => {
    if (!focus) return;
    const t = setTimeout(() => setFocus(null), 4500);
    return () => clearTimeout(t);
  }, [focus]);
  if (!s) return <Header />;

  const track = async (f: () => Promise<unknown>) => { inflight.current++; try { await f(); } finally { inflight.current--; } };
  const send: Send = (event, value = {}) => track(() => act("/customer/event", { event, value }, (r) => apply(r.state)));
  const editable = new Set(s.steps.filter((x) => x.can_open && x.status !== "current").map((x) => x.panel_id));
  const chat = (text: string) => track(async () => {
    setBusy(true);
    set({ ...s, chat: [...s.chat, { id: -1, who: "owner", text, at: "", facts: {}, step: "", options: [] }] });
    try {
      const r = await call<{ state: State; confirm: Confirm | null }>("/customer/chat", { text });
      apply(r.state);
      if (r.confirm) { const c = r.confirm; ui.confirm(c, async () => apply((await call<{ state: State }>("/customer/event", { event: c.action, value: c.params, confirm: true })).state)); }
    } catch (e) { ui.fail(e); call<State>("/customer").then(set).catch(() => {}); }
    setBusy(false);
  });
  const goto = async (panel: string, component: string, field: string) => { await send("open", { panel }); setFocus({ panel, component, field }); };

  return (
    <EvidenceProvider>{(viewer) => (
      <div className="app">
        <Header module={s.module}>
          {s.parked.map((x) => <button key={x.index} className="btn" onClick={() => send("resume", { index: x.index })}>{x.label}</button>)}
          {s.started && <button className="btn" onClick={() => send("new_chat")}>開啟新對話</button>}
          <button className="btn line" onClick={() => setCall(true)}>{s.callback ? `已預約 ${s.callback}` : "預約行員回電"}</button>
        </Header>
        {!s.started ? (
          <main className="home">
            <div className="hello">{s.chat.map((m) => m.who === "agent" ? <p key={m.id}>{m.text}</p> : <div key={m.id} className="msg me"><div className="bub">{m.text}</div></div>)}</div>
            {s.chat[s.chat.length - 1]?.options?.length > 0 && !busy && <div className="chips">{s.chat[s.chat.length - 1].options.map((o) => <button key={o} className="chip" onClick={() => chat(o)}>{o}</button>)}</div>}
            <Composer big placeholder="因年底訂單增加，擬申請 500 萬元購置木料" busy={busy} onSend={chat} />
          </main>
        ) : (
          <main className="cust">
            <section className="pane chat"><ChatLog list={s.chat} busy={busy} editable={editable} edit={(step) => send("goto", { step })} pick={chat} /><Composer placeholder="擔保品是什麼？" busy={busy} onSend={chat} /></section>
            <section className="pane work"><FactsProvider value={s.facts}>
              <div className="scroll">
                {s.progress.length > 0 && <Progress nodes={s.progress} act={(b) => goto(b.panel, b.component, b.field)} questions={() => goto("qa", "qa", "")} />}
                <Panels steps={s.steps} panels={s.panels} send={send} focus={focus} />
              </div></FactsProvider>
              {viewer}
            </section>
          </main>
        )}
        {call_ && <Callback s={s} close={() => setCall(false)} pick={(slot) => track(() => act("/customer/callback", { slot }, (r) => { apply(r.state); setCall(false); }))} />}
      </div>
    )}</EvidenceProvider>
  );
}

function Header({ module, children }: { module?: string; children?: React.ReactNode }) {
  return (
    <header className="top">
      <a className="brand" href="#/customer"><span className="mark" />華南銀行<em>AI 金融夥伴</em></a>
      {module && <span className="mod">{module}</span>}
      <span className="tag">示範資料</span>
      <span className="grow" />
      <span className="ai">AI 協助產生・行員覆核</span>
      {children}
    </header>
  );
}

function Callback({ s, close, pick }: { s: State; close: () => void; pick: (slot: string) => void }) {
  return (
    <div className="scrim center" onClick={close}><div className="modal" role="dialog" aria-modal="true" onClick={(e) => e.stopPropagation()}>
      <h3>預約行員回電</h3>
      <ul>{s.situation.map((x) => <li key={x}>{x}</li>)}</ul>
      <div className="slots">{s.slots.map((x) => <button key={x} className={x === s.callback ? "chip on" : "chip"} onClick={() => pick(x)}>{x}</button>)}</div>
      <div className="row end"><button className="btn" onClick={close}>關閉</button></div>
    </div></div>
  );
}
