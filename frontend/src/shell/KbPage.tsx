// 知識庫助理頁（F-245～F-248，README 21.4）：左邊跟 kb_assistant 對話，右邊顯示助理打開的文件。
// 網址：#/kb?q=問題（F-247，首頁搜尋框，自動送出後把 q 拿掉）、#/kb?doc=KB-POL-02&sec=段落 id（F-248；舊的 hl= 也接受）、from=wealth（回到工作台）。
// session：第一次送出時才建（POST /api/sessions，workflow_id=kb_assistant）；之後 /api/chat 的 NDJSON 事件：
//   tool_call search_bank_docs → 記搜尋關鍵字；doc_opened（或 open_bank_doc 的 tool_result）→ 右邊換文件、捲到並標亮那段；
//   message → 回答（引用膠囊點了右邊切到那段）；error → 錯誤泡泡。
import { displayText } from "../lib/displayText";
import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { api, streamEvents } from "../api";
import { useAuth } from "../auth/AuthContext";
import type { Role } from "../auth/types";
import { CitedText } from "../components/CitedText";
import { KbDocView } from "../components/KnowledgePanel";
import { ROUTES, href, type RouteName } from "../router";
import type { AgentEvent, Citation } from "../types";
import { IconKb } from "./Icons";

const BACK: RouteName[] = ["wealth", "credit", "retail", "compliance", "marketing", "research", "service_qa"];
const WORKFLOW = "kb_assistant";
const SESSION_CUSTOMER = "KB"; // kb_assistant 不綁客戶；customer_id 是必填欄位，放固定值

// 開場畫面的範例問題（工程預設，依角色挑；K1、K2 是 mock 劇本的問題）
const WEALTH = ["高齡客戶推介基金要注意什麼？", "客戶 KYC 到期還能申購基金嗎？"];
const CREDIT = ["企業授信 3,000 萬要誰核決？", "中小企業週轉金貸款要準備哪些文件？"];
const COMPLIANCE = ["廣告文宣有哪些禁用語？", "有哪些廣告不實的裁罰案例？"];
function samplesFor(role: Role | undefined): string[] {
  if (role === "advisor" || role === "wealth_supervisor" || role === "researcher" || role === "research_head") return [...WEALTH, CREDIT[0], COMPLIANCE[0]];
  if (role === "rm" || role === "credit_reviewer") return [...CREDIT, WEALTH[0], COMPLIANCE[0]];
  if (role === "compliance_officer" || role === "compliance_head" || role === "marketing_planner" || role === "marketing_head")
    return [...COMPLIANCE, WEALTH[0], CREDIT[0]];
  return [WEALTH[0], CREDIT[0], COMPLIANCE[0], WEALTH[1]];
}

interface Answer {
  id: number;
  role: "assistant" | "error";
  text: string;
  citations: Citation[];
}
interface Turn {
  id: number;
  question: string;
  searches: string[];
  opened: string[];
  answers: Answer[];
}
interface DocView {
  docId: string;
  sec: string;
  nonce: number;
}

const isMobile = () => window.matchMedia("(max-width: 900px)").matches;

export function KbPage({ params }: { params: Record<string, string> }) {
  const { me } = useAuth();
  const from = BACK.find((r) => r === params.from);
  const [turns, setTurns] = useState<Turn[]>([]);
  const [busy, setBusy] = useState(false);
  const [text, setText] = useState("");
  const [view, setView] = useState<DocView | null>(null);
  const [docs, setDocs] = useState<string[]>([]); // 這次對話打開過或引用過的文件
  const sessionRef = useRef("");
  const genRef = useRef(0); // 按「新對話」就 +1，舊對話還在串流的事件丟掉
  const idRef = useRef(1);
  const bottom = useRef<HTMLDivElement>(null);
  const docPane = useRef<HTMLElement>(null);
  const handledQ = useRef("");

  useEffect(() => {
    bottom.current?.scrollIntoView({ behavior: "smooth" });
  }, [turns, busy]);

  const addDoc = (docId: string) => setDocs((d) => (d.includes(docId) ? d : [...d, docId]));

  /** 右邊顯示某份文件、捲到並標亮某段；same＝同一份同一段就不重捲（串流裡 doc_opened 與 tool_result 會各來一次） */
  const showDoc = useCallback((docId: string, sec: string, force = true) => {
    if (!docId) return;
    setView((v) => (!force && v && v.docId === docId && v.sec === sec ? v : { docId, sec, nonce: (v?.nonce ?? 0) + 1 }));
    addDoc(docId);
  }, []);

  const newConversation = useCallback(() => {
    genRef.current += 1;
    sessionRef.current = "";
    setTurns([]);
    setView(null);
    setDocs([]);
    setBusy(false);
    setText("");
  }, []);

  const createSession = async () => {
    const { session_id } = await api.createSession(SESSION_CUSTOMER, WORKFLOW);
    sessionRef.current = session_id;
    return session_id;
  };

  const send = useCallback(async (raw: string) => {
    const question = raw.trim();
    if (!question) return;
    const gen = genRef.current;
    const turnId = idRef.current++;
    const live = () => gen === genRef.current;
    const update = (f: (t: Turn) => Turn) => live() && setTurns((ts) => ts.map((t) => (t.id === turnId ? f(t) : t)));
    const answer = (role: Answer["role"], body: string, citations: Citation[] = []) =>
      update((t) => ({ ...t, answers: [...t.answers, { id: idRef.current++, role, text: body, citations }] }));
    const opened = (docId: string) => update((t) => (t.opened.includes(docId) ? t : { ...t, opened: [...t.opened, docId] }));
    const inputs = new Map<string, Record<string, unknown>>();

    const onEvent = (e: AgentEvent) => {
      if (!live()) return;
      if (e.type === "tool_call") {
        inputs.set(e.call_id, e.input);
        if (e.tool === "search_bank_docs") {
          const q = String(e.input.query ?? "").trim();
          update((t) => ({ ...t, searches: [...t.searches, q] }));
        }
      } else if (e.type === "doc_opened") {
        showDoc(e.doc_id, e.section_id ?? "", false);
        opened(e.doc_id);
      } else if (e.type === "tool_result" && e.tool === "open_bank_doc" && e.ok) {
        // 沒有 doc_opened 事件時的後備：用工具輸入（或結果）判斷打開了哪份
        const input = inputs.get(e.call_id) ?? {};
        const result = (e.result ?? {}) as Record<string, unknown>;
        const docId = String(input.doc_id ?? result.doc_id ?? "");
        if (docId) {
          showDoc(docId, String(input.section_id ?? result.section_id ?? ""), false);
          opened(docId);
        }
      } else if (e.type === "message") {
        answer("assistant", e.text, e.citations);
        for (const c of e.citations) if (c.valid && c.passage) addDoc(c.passage.doc_id);
      } else if (e.type === "error") {
        answer("error", e.message);
      }
    };

    setTurns((ts) => [...ts, { id: turnId, question, searches: [], opened: [], answers: [] }]);
    setBusy(true);
    try {
      const sid = sessionRef.current || (await createSession());
      if (!live()) return;
      try {
        await streamEvents("/api/chat", { session_id: sid, message: question }, onEvent);
      } catch (err) {
        // 重置 Demo 後 session 被清掉 → 重建一次再送
        if (!/session 不存在/.test((err as Error).message) || !live()) throw err;
        const sid2 = await createSession();
        if (!live()) return;
        await streamEvents("/api/chat", { session_id: sid2, message: question }, onEvent);
      }
    } catch (err) {
      answer("error", `連線錯誤：${(err as Error).message}`);
    } finally {
      if (live()) setBusy(false);
    }
  }, [showDoc]);

  // F-247：#/kb?q=… → 開新對話、自動送出，再把網址的 q 拿掉（重新整理不會重送）
  const q = params.q ?? "";
  useEffect(() => {
    if (!q) {
      handledQ.current = "";
      return;
    }
    if (handledQ.current === q) return; // StrictMode 會跑兩次
    handledQ.current = q;
    newConversation();
    send(q);
    const rest = Object.fromEntries(Object.entries(params).filter(([k]) => k !== "q"));
    window.location.replace(href("kb", rest));
    // 只看 q
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [q]);

  // F-248：#/kb?doc=…&sec=…（舊連結用 hl=）→ 右邊顯示那份、捲到那段；左邊維持目前的對話（新進來就是開場畫面）
  const linkDoc = params.doc ?? "";
  const linkSec = params.sec || params.hl || "";
  useEffect(() => {
    if (linkDoc) showDoc(linkDoc, linkSec);
  }, [linkDoc, linkSec, showDoc]);

  const openCitation = (c: Citation) => {
    if (!c.passage) return;
    showDoc(c.passage.doc_id, c.id);
    if (isMobile()) docPane.current?.scrollIntoView({ behavior: "smooth", block: "start" });
  };

  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (busy || !text.trim()) return;
    send(text);
    setText("");
  };

  const composer = (big: boolean) => (
    <form className={big ? "kba-ask" : "composer"} onSubmit={submit}>
      <input value={text} onChange={(e) => setText(e.target.value)} placeholder={big ? "輸入問題，例如：高齡客戶推介基金要注意什麼？" : "繼續追問…"}
        disabled={busy} aria-label="問知識庫助理" autoFocus={big} />
      <button type="submit" disabled={busy || !text.trim()}>送出</button>
    </form>
  );

  const others = docs.filter((d) => d !== view?.docId);

  return (
    <div className="shell-kb">
      <header className="topbar shell-subbar">
        <div className="shell-subbar-title">知識庫助理</div>
        <div className="kba-actions">
          {from && (
            // 回到工作台：工作台在外框層沒有卸載，對話與 session 都還在
            <button type="button" className="btn-reset" onClick={() => window.history.length > 1 ? window.history.back() : (window.location.hash = href(from))}>
              ← 回到{ROUTES[from].label}
            </button>
          )}
          <button type="button" className="btn-reset" onClick={newConversation}>新對話</button>
        </div>
      </header>
      <div className="kba">
        <section className="kba-chat" aria-label="對話">
          {turns.length === 0 ? (
            <div className="kba-hello">
              <h2>想查什麼規定？</h2>
              {composer(true)}
              <div className="kba-samples">
                {samplesFor(me?.role).map((s) => (
                  <button type="button" key={s} disabled={busy} onClick={() => send(s)}>{s}</button>
                ))}
              </div>
            </div>
          ) : (
            <>
              <div className="messages">
                {turns.map((t, i) => {
                  const pendingTurn = busy && i === turns.length - 1;
                  return (
                    <div key={t.id} className="kba-turn">
                      <div className="bubble bubble-user">{t.question}</div>
                      {(t.searches.length > 0 || t.opened.length > 0) && (
                        <details className="kba-trace">
                          <summary>查了 {t.searches.length} 次、打開 {t.opened.length} 份文件</summary>
                          <ul>
                            {t.searches.map((s, k) => <li key={`s${k}`}>搜尋「{s}」</li>)}
                            {t.opened.map((d) => (
                              <li key={`o${d}`}>打開 <button type="button" className="cite" onClick={() => showDoc(d, "")}>{d}</button></li>
                            ))}
                          </ul>
                        </details>
                      )}
                      {t.answers.map((a) => (
                        <div key={a.id} className={`bubble bubble-${a.role}`}>
                          {a.role === "assistant" ? <CitedText text={displayText(a.text)} citations={a.citations} onOpen={openCitation} rich /> : a.text}
                        </div>
                      ))}
                      {pendingTurn && <div className="typing">助理查詢中…</div>}
                    </div>
                  );
                })}
                <div ref={bottom} />
              </div>
              {composer(false)}
            </>
          )}
        </section>
        <section className="kba-doc" ref={docPane} aria-label="文件">
          {view ? (
            <>
              <article className="kb-doc">
                <KbDocView docId={view.docId} highlight={view.sec} nonce={view.nonce} />
              </article>
              {others.length > 0 && (
                <div className="kba-others">
                  <span>這次對話查到的其他文件：</span>
                  {others.map((d) => (
                    <button type="button" key={d} className="cite" onClick={() => showDoc(d, "")}>{d}</button>
                  ))}
                </div>
              )}
            </>
          ) : (
            <div className="kba-empty" aria-hidden="true"><IconKb /></div>
          )}
        </section>
      </div>
    </div>
  );
}
