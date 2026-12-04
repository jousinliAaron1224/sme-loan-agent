// 照抄自組員客戶端 repo（AI 金融夥伴）frontend/src/pages/Customer.tsx，來源 commit 7b59d45；改動見 web/src/business/CustomerApp.tsx 檔頭；F-320 拿掉標題列「示範資料」標籤。
import { useEffect, useRef, useState } from "react";
import type { Scope } from "../../personal/finance";
import { call } from "../api";
import { FactsProvider } from "../components/Evidence";
import Panels, { type Send } from "../components/Panels";
import Progress from "../components/Progress";
import { bizService } from "../services";
import type { Confirm, Focus, State } from "../types";
import { ChatLog, Composer, useAct, useUi } from "../ui";
import { displayName, displayText } from "../../lib/displayText";

export default function Customer({ viewer, start, personalLoan, financeScope }: {
  viewer: React.ReactNode; start?: string; personalLoan: boolean; financeScope?: Scope;
}) {
  const ui = useUi();
  const path = ui.customerPath;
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
      call<State>(path).then((n) => { if (live && !inflight.current) set(n); }).catch((e) => first && ui.fail(e));
    };
    load(true);
    const t = setInterval(load, 1000);
    return () => { live = false; clearInterval(t); };
    // eslint-disable-next-line
  }, [path]);
  useEffect(() => {
    if (!focus) return;
    const t = setTimeout(() => setFocus(null), 4500);
    return () => clearTimeout(t);
  }, [focus]);
  // 從企業服務首頁點卡片進來（#/business/<模組 id>）：還沒開始就代客戶送出該服務的第一句話；
  // 正在辦別的業務時，先確認「開啟新對話」再開始；已經在同一個模組就接著辦。
  const kicked = useRef(false);
  useEffect(() => {
    if (!s || kicked.current || !start || personalLoan) return;
    kicked.current = true;
    const svc = bizService(start);
    if (!svc || (s.started && s.module_id === start)) return;
    const open = async () => {
      const text = svc.opener;
      if (!text) { // 沒有 opener（企業貸款）：直接進對話＋工作頁，不經首頁開場畫面
        inflight.current++;
        try { await act("/customer/start", { module: start }, (r) => apply(r.state)); } finally { inflight.current--; }
        return;
      }
      inflight.current++;
      setBusy(true);
      set((p) => p && { ...p, chat: [...p.chat, { id: -1, who: "owner", text, at: "", facts: {}, step: "", options: [] }] });
      try { apply((await call<{ state: State }>("/customer/chat", { text })).state); } catch (e) { ui.fail(e); }
      setBusy(false);
      inflight.current--;
    };
    if (s.started) act("/customer/event", { event: "new_chat", value: {} }, (r) => { apply(r.state); open(); });
    else open();
    // eslint-disable-next-line
  }, [s]);
  if (!s) return <Header personalLoan={personalLoan} />;

  const track = async (f: () => Promise<unknown>) => { inflight.current++; try { await f(); } finally { inflight.current--; } };
  const send: Send = (event, value = {}) => track(() => act(`${path}/event`, { event, value }, (r) => apply(r.state)));
  const editable = new Set(s.steps.filter((x) => x.can_open && x.status !== "current").map((x) => x.panel_id));
  const chat = (text: string) => track(async () => {
    setBusy(true);
    set({ ...s, chat: [...s.chat, { id: -1, who: "owner", text, at: "", facts: {}, step: "", options: [] }] });
    try {
      const r = await call<{ state: State; confirm: Confirm | null }>(`${path}/chat`, { text });
      apply(r.state);
      if (r.confirm) {
        const c = r.confirm;
        ui.confirm(c, () => track(async () => {
          const confirmed = await call<{ state: State }>(`${path}/event`, { event: c.action, value: c.params, confirm: true });
          apply(confirmed.state);
        }));
      }
    } catch (e) { ui.fail(e); call<State>(path).then(set).catch(() => {}); }
    setBusy(false);
  });
  // 首頁開場是企業貸款的問句；進到其他模組時從客戶第一句話開始顯示
  const first = s.chat.findIndex((m) => m.who === "owner");
  const shown = !personalLoan && s.module_id && s.module_id !== "sme-loan" && first > 0 ? s.chat.slice(first) : s.chat;
  const goto = async (panel: string, component: string, field: string) => { await send("open", { panel }); setFocus({ panel, component, field }); };
  const loanInputs = personalLoan && s.stage !== "submitted" && s.at === "basic" && (
    <div className="pf-loan-inputs">
      <div className="row">
        <button type="button" className="btn" disabled={busy} onClick={() => send("demo")}>帶入翻修案例</button>
        <button type="button" className="btn" disabled={busy} onClick={() => send("import_budget", {
          scope: financeScope && (financeScope.start || financeScope.end || financeScope.account_id) ? financeScope : undefined,
        })}>使用我的收支資料</button>
      </div>
      {s.budget_source && <p className="pf-budget-source">收支來源為{s.budget_source.source} · {s.budget_source.account} · {s.budget_source.scope.start} 至 {s.budget_source.scope.end}。可在試算資料中校正。</p>}
    </div>
  );
  const loanPrompt = s.started ? (s.at === "plans" ? "每月少 5,000 元加班收入" : "請輸入您的回答或問題") : "想借 18 萬元翻修住家";
  const businessPrompt = s.started ? "擔保品是什麼？" : "因年底訂單增加，擬申請 500 萬元購置木料";

  return (
      <div className="app">
        <Header module={s.module} personalLoan={personalLoan}>
          {s.parked.map((x) => <button key={x.index} className="btn" onClick={() => send("resume", { index: x.index })}>{displayName(x.label)}</button>)}
          {s.started && <button className="btn" onClick={() => send("new_chat")}>開啟新對話</button>}
        </Header>
        <main className="cust">
          <section className="pane chat">
            <ChatLog list={shown} busy={busy} editable={editable} edit={(step) => send("goto", { step })} pick={chat} />
            <Composer placeholder={personalLoan ? loanPrompt : businessPrompt} busy={busy} onSend={chat} />
          </section>
          <section className="pane work">
            {(s.started || personalLoan) && <>
              <FactsProvider value={s.facts}>
                <div className="scroll">
                  {s.progress.length > 0 && <Progress nodes={s.progress} act={(b) => goto(b.panel, b.component, b.field)} questions={() => goto("qa", "qa", "")} />}
                  {loanInputs}
                  <Panels steps={s.steps} panels={s.panels} send={send} focus={focus} />
                </div>
              </FactsProvider>
              {viewer}
            </>}
          </section>
        </main>
        {call_ && <Callback s={s} close={() => setCall(false)} pick={(slot) => track(() => act("/customer/callback", { slot }, (r) => { apply(r.state); setCall(false); }))} />}
      </div>
  );
}

function Header({ module, personalLoan, children }: { module?: string; personalLoan: boolean; children?: React.ReactNode }) {
  return (
    <header className="top">
      <a className="brand" href={personalLoan ? "#/personal" : "#/business"}><span className="mark" />華南銀行<em>AI 金融夥伴</em></a>
      {module && <span className="mod">{displayName(module)}</span>}
      {/* F-320：「示範資料」標籤拿掉 */}
      <span className="grow" />
      {children}
      <nav className="exit">
        <a href={personalLoan ? "#/personal" : "#/business"}>{personalLoan ? "個人服務" : "企業服務"}</a>
        <a href="#/">回首頁</a>
      </nav>
    </header>
  );
}

function Callback({ s, close, pick }: { s: State; close: () => void; pick: (slot: string) => void }) {
  return (
    <div className="scrim center" onClick={close}><div className="modal" role="dialog" aria-modal="true" onClick={(e) => e.stopPropagation()}>
      <h3>預約行員回電</h3>
      <ul>{s.situation.map((x) => <li key={x}>{displayText(x)}</li>)}</ul>
      <div className="slots">{s.slots.map((x) => <button key={x} className={x === s.callback ? "chip on" : "chip"} onClick={() => pick(x)}>{x}</button>)}</div>
      <div className="row end"><button className="btn" onClick={close}>關閉</button></div>
    </div></div>
  );
}
