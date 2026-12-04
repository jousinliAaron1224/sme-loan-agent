// F-283 引導式工作頁（README 23.1）：模組只傳設定（GuidedConfig），版型、步驟、進度軸、對話、清單都在這裡。
// 對話型（5.1）：清單 240px｜對話 360px｜工作頁；文件型（5.2）：清單｜文件本體（模組自己的元件）｜步驟 400px＋「問 AI」抽屜。
// 版面與互動參考 web/src/business/CustomerApp.tsx（不 import web/，鐵律 31）。
import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { navigate } from "../router";
import { ChatColumn } from "./ChatColumn";
import { getGuided, sendChat, sendEvent } from "./guidedApi";
import { ProgressAxis } from "./ProgressAxis";
import { StepList } from "./StepList";
import type { Basis, GuidedEvent, GuidedState, GuidedStreamEvent, ModuleId, ProgressNode } from "./types";
import "./guided.css";

export interface ListItem { id: string; title: string; sub?: string }
export interface ListGroup { label: string; items: ListItem[] }

export interface GuidedConfig {
  module: ModuleId;
  layout: "chat" | "doc";
  /** 左欄兩層目錄（第一層狀態、第二層客戶或案件）；0 筆的群組不顯示 */
  loadList: () => Promise<ListGroup[]>;
  /** 沒指定時先開哪一個 */
  defaultId: string;
  /** 文件型：中間的文件本體（法遵 DocView、投研 ReportView、客服 CallTranscript…） */
  renderDoc?: (state: GuidedState, refresh: () => void) => ReactNode;
  /** 某一步多放的東西（key = step id） */
  renderExtra?: (state: GuidedState) => Record<string, ReactNode>;
  /** 選了別的案件（例：同步網址 #/wealth?customer=W003） */
  onSelect?: (id: string) => void;
}

export function GuidedPage({ config, subjectId }: { config: GuidedConfig; subjectId?: string }) {
  const { module, layout } = config;
  const [groups, setGroups] = useState<ListGroup[]>([]);
  const [closed, setClosed] = useState<Record<string, boolean>>({});
  const [id, setId] = useState(subjectId || config.defaultId);
  const [state, setState] = useState<GuidedState | null>(null);
  const [progress, setProgress] = useState<ProgressNode[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [drawer, setDrawer] = useState(false);
  const idRef = useRef(id);
  idRef.current = id;

  const reloadList = useCallback(() => config.loadList().then(setGroups).catch(() => setGroups([])), [config]);
  const load = useCallback(
    (sid: string) => {
      setError("");
      getGuided(module, sid).then((s) => idRef.current === sid && setState(s)).catch((e: Error) => setError(e.message));
    },
    [module],
  );
  useEffect(() => {
    reloadList();
  }, [reloadList]);
  useEffect(() => {
    load(id);
  }, [id, load]);
  useEffect(() => {
    if (subjectId && subjectId !== idRef.current) setId(subjectId);
  }, [subjectId]);

  const onStream = (e: GuidedStreamEvent) => {
    if (e.type === "progress") setProgress(e.progress.map((n) => ({ ...n })));
    else if (e.type === "state") setState(e.state);
    else if (e.type === "error") setError(e.message);
  };
  const run = async (p: Promise<void>) => {
    setBusy(true);
    setError("");
    try {
      await p;
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
      reloadList();
    }
  };
  const send = (event: GuidedEvent, value?: Record<string, unknown>) => {
    if (busy) return;
    setProgress([]);
    run(sendEvent(module, id, event, value, onStream));
  };
  const ask = (text: string) => run(sendChat(module, id, text, onStream));
  const select = (sid: string) => {
    if (busy || sid === id) return;
    setState(null);
    setProgress([]);
    setId(sid);
    config.onSelect?.(sid);
  };
  const restart = () => {
    if (window.confirm("清除這個案件的引導進度？已送出的不受影響。")) send("restart");
  };
  const openBasis = (b: Basis) => b.doc_id && navigate("kb", { doc: b.doc_id, ...(b.highlight ? { hl: b.highlight } : {}), from: module });

  const extra = state && config.renderExtra ? config.renderExtra(state) : undefined;
  const list = (
    <nav className="g-list" aria-label="清單">
      {groups.filter((g) => g.items.length).map((g) => (
        <div key={g.label} className="g-group">
          <button type="button" className="g-group-h" onClick={() => setClosed((c) => ({ ...c, [g.label]: !c[g.label] }))}>
            <i>{closed[g.label] ? "▸" : "▾"}</i>
            {g.label}
            <em>{g.items.length}</em>
          </button>
          {!closed[g.label] &&
            g.items.map((it) => (
              <button key={it.id} type="button" className={`g-item${it.id === id ? " on" : ""}`} disabled={busy} onClick={() => select(it.id)}>
                <b>{it.title}</b>
                {it.sub && <span>{it.sub}</span>}
              </button>
            ))}
        </div>
      ))}
    </nav>
  );
  const steps = state && (
    <div className="g-work">
      <div className="g-work-h">
        <b>{state.title}</b>
        <span className="g-grow" />
        <button type="button" className="g-link" disabled={busy} onClick={restart}>
          重新開始
        </button>
      </div>
      {error && (
        <div className="g-err" role="alert" onClick={() => setError("")}>
          {error}
        </div>
      )}
      <ProgressAxis nodes={progress.length ? progress : state.progress} />
      <StepList steps={state.steps} send={send} busy={busy} focus={state.focus} onOpenBasis={openBasis} extra={extra} />
    </div>
  );
  const chat = state && <ChatColumn chat={state.chat} send={send} onAsk={ask} busy={busy} currentStep={state.at} />;

  if (layout === "doc")
    return (
      <div className="g-page g-doc-layout">
        {list}
        <main className="g-docmain">{state && config.renderDoc?.(state, () => load(id))}</main>
        <aside className="g-side">
          {steps ?? <div className="g-empty">{error || "載入中"}</div>}
          <button type="button" className="g-btn g-ask" onClick={() => setDrawer(true)}>
            問 AI
          </button>
        </aside>
        {drawer && (
          <>
            <div className="g-scrim" onClick={() => setDrawer(false)} />
            <aside className="g-drawer" role="dialog" aria-label="問 AI">
              <div className="g-row">
                <b>問 AI</b>
                <span className="g-grow" />
                <button type="button" className="g-link" onClick={() => setDrawer(false)}>
                  關閉
                </button>
              </div>
              {chat}
            </aside>
          </>
        )}
      </div>
    );
  return (
    <div className="g-page g-chat-layout">
      {list}
      {chat ?? <section className="g-chat" />}
      <main className="g-main">{steps ?? <div className="g-empty">{error || "載入中"}</div>}</main>
    </div>
  );
}
