// 投研報告頁（README 第 17 節，F-173）。介面約定：props 不改名；view＝"advisor"（研究員）／"supervisor"（研究主管）／"admin"。
// 設計照 15.0：畫面先行（上方階段條＋下一步提示）、按鈕驅動（AI 起草／AI 審稿／產生客戶版／送主管發布，右欄進度打勾）、
// 結果是卡片（審稿意見、檢查）、對話是輔助（右下角「問 AI」）、人做決定（發布由研究主管按確認）。
// 網址帶 ?demo=1 時用 mock.ts 的假資料走完 demo 腳本。
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ChatPanel } from "../components/ChatPanel";
import { ConfirmCard } from "../components/ConfirmCard";
import { StepsPanel, TOOL_LABELS, type Turn } from "../components/StepsPanel";
import { href } from "../router";
import type { AgentEvent, ChatItem } from "../types";
import { resetMock } from "./mock";
import { isDemo, researchApi, type StreamKind } from "./researchApi";
import { ReportView } from "./ReportView";
import { CheckTab, DataTab, HouseViewTab, ProgressList, ReviewTab, type ProgressStep } from "./SidePanels";
import type { Edition, ReportSummary, ResearchEvent, ResearchReport } from "./types";
import "./research.css";

type View = "advisor" | "supervisor" | "admin";
type SideTab = "progress" | "data" | "view" | "review" | "check" | "steps";

Object.assign(TOOL_LABELS, {
  get_market_snapshot: "市場快照",
  detect_moves: "顯著變動偵測",
  get_news: "查新聞與事件",
  get_macro: "查總經數據",
  make_chart: "產生圖表",
  propose_house_view: "資產觀點表",
  write_report_section: "寫月報段落",
  check_research: "研究規則檢查",
  make_client_version: "產生客戶版",
  submit_compliance_review: "送法遵審查",
  publish_report: "發布月報（研究主管確認）",
  add_to_kb: "加入知識庫",
});

const PLANS: Record<StreamKind | "rewrite" | "decide", { title: string; plan: string[] }> = {
  draft: { title: "AI 起草", plan: ["市場快照", "顯著變動", "新聞與總經", "圖表", "觀點表", "撰寫", "規則檢查", "完成"] },
  review: { title: "AI 審稿", plan: ["讀報告與 facts", "找可能被質疑的地方", "提出問題"] },
  client: { title: "產生客戶版", plan: ["產生客戶版", "客戶版規則檢查", "送法遵（流程 C）", "法遵核決"] },
  publish: { title: "送主管發布", plan: ["檢查發布條件", "等研究主管確認"] },
  rewrite: { title: "重寫這段", plan: [] },
  decide: { title: "發布", plan: [] },
};

const STAGES = ["起草", "審稿", "客戶版・法遵", "發布"];
const AGENT_TYPES = new Set(["turn_start", "thought", "tool_call", "tool_result", "confirmation_required", "message", "error", "done"]);

function stageOf(r: ResearchReport): number {
  if (r.status === "published") return 4;
  if (r.status === "pending_publish") return 3;
  if (r.status === "pending_compliance" || r.client_version) return 2;
  if (r.review_questions.length || r.status === "reviewing") return 1;
  return 0;
}

/** 下一步：一句提示＋哪個按鈕是主要按鈕 */
function nextStep(r: ResearchReport, role: View): { text: string; key: StreamKind | "confirm" | "" } {
  const cv = r.client_version;
  if (r.status === "published") return { text: `已發布，知識庫多了 ${r.publish.kb_doc_id ?? r.report_id}`, key: "" };
  if (r.publish.pending_action) return role === "advisor" ? { text: "已送出，等研究主管確認發布", key: "" } : { text: "請確認發布（下方確認卡）", key: "confirm" };
  if (role === "supervisor") return { text: "研究員送發布後，確認卡會出現在這裡", key: "" };
  if (!r.sections.length) return { text: "按「AI 起草」，Agent 會拿資料、算數字、寫草稿", key: "draft" };
  if ((r.check?.block_count ?? 0) > 0) return { text: "先處理「檢查」的 BLOCK（改段落或改觀點）", key: "" };
  if (!r.review_questions.length) return { text: "按「AI 審稿」，讓審稿員先挑毛病", key: "review" };
  if (r.gates.high_open > 0) return { text: `「審稿意見」還有 ${r.gates.high_open} 題 high，回覆或改段落`, key: "" };
  if (!cv || cv.compliance_status === "none") return { text: "按「產生客戶版」，對外版會自動送法遵", key: "client" };
  if (cv.compliance_status === "reviewing") return { text: `客戶版法遵審查中（${cv.compliance_case_id}）`, key: "" };
  return { text: "按「送主管發布」", key: "publish" };
}

export function ResearchPage({ params, view }: { params: Record<string, string>; view: "advisor" | "supervisor" | "admin" }) {
  const [demo, setDemo] = useState(() => isDemo(params));
  useEffect(() => { if (isDemo(params)) setDemo(true); }, [params]);
  const api = useMemo(() => researchApi(demo), [demo]);
  const [demoRole, setDemoRole] = useState<View | null>(null);
  const role: View = demoRole ?? view;
  const canEdit = role !== "supervisor";
  const canConfirm = role !== "advisor";

  const [list, setList] = useState<ReportSummary[]>([]);
  const [reportId, setReportId] = useState(params.report ?? "");
  const [report, setReport] = useState<ResearchReport | null>(null);
  const [edition, setEdition] = useState<Edition>("advisor");
  const [sideTab, setSideTab] = useState<SideTab>("data");
  const [busy, setBusy] = useState(false);
  const [progress, setProgress] = useState<{ title: string; plan: string[]; steps: ProgressStep[] } | null>(null);
  const [turns, setTurns] = useState<Turn[]>([]);
  const [notice, setNotice] = useState("");
  const [focus, setFocus] = useState("");
  const [askOpen, setAskOpen] = useState(false);
  const [chat, setChat] = useState<ChatItem[]>([]);
  const [chatBusy, setChatBusy] = useState(false);
  const [pendingCard, setPendingCard] = useState<ResearchReport["publish"]["pending_action"]>(null);
  const seq = useRef(1);
  const ridRef = useRef(reportId);
  ridRef.current = reportId;

  const loadList = useCallback(async () => {
    try {
      const rows = await api.list();
      setList(rows);
      if (!ridRef.current && rows.length) {
        const pick = (role === "supervisor" && rows.find((r) => r.status === "pending_publish")) || rows.find((r) => r.status !== "published") || rows[0];
        setReportId(pick.report_id);
      }
    } catch (e) {
      setNotice(`讀報告清單失敗：${(e as Error).message}`);
    }
  }, [api, role]);

  const loadReport = useCallback(async (id: string) => {
    if (!id) return;
    try {
      const r = await api.get(id);
      setReport(r);
      setPendingCard(r.publish.pending_action);
    } catch (e) {
      setNotice(`讀報告失敗：${(e as Error).message}`);
    }
  }, [api]);

  useEffect(() => { loadList(); }, [loadList]);
  useEffect(() => { if (params.report) setReportId(params.report); }, [params.report]);
  useEffect(() => {
    setEdition("advisor");
    setFocus("");
    setProgress(null);
    loadReport(reportId);
  }, [reportId, loadReport]);

  // 客戶版在法遵審查中（流程 C 非同步）→ 每 5 秒重抓一次
  const reviewing = report?.client_version?.compliance_status === "reviewing";
  useEffect(() => {
    if (!reviewing || busy) return;
    const t = window.setInterval(() => {
      api.syncCompliance(ridRef.current).then((nr) => setReport((old) => (old ? { ...nr, news: old.news, macro: old.macro } : nr))).catch(() => undefined);
      loadList();
    }, 5000);
    return () => window.clearInterval(t);
  }, [reviewing, busy, api, loadList]);

  const pushChat = (r: ChatItem["role"], text: string) => setChat((c) => [...c, { id: seq.current++, role: r, text }]);

  const onEvent = (turnId: number) => (e: ResearchEvent) => {
    if (AGENT_TYPES.has(e.type)) setTurns((ts) => ts.map((t) => (t.id === turnId ? { ...t, events: [...t.events, e as AgentEvent] } : t)));
    switch (e.type) {
      case "report_progress":
        setProgress((p) => {
          if (!p) return p;
          const steps = p.steps.filter((s) => s.step !== e.step).concat({ step: e.step, label: e.label, done: e.done });
          return { ...p, steps };
        });
        break;
      case "report_updated":
        // 串流中的報告沒有右欄資料（新聞、總經、快照另一支 API）：沿用畫面上已有的
        setReport((old) => (old && old.report_id === e.report.report_id && !e.report.news.length
          ? { ...e.report, news: old.news, macro: old.macro, snapshot: e.report.snapshot.length ? e.report.snapshot : old.snapshot }
          : e.report));
        setPendingCard(e.report.publish.pending_action);
        break;
      case "section_updated":
        setReport((r) => {
          if (!r || r.report_id !== e.report_id) return r;
          if (e.edition === "client" && r.client_version)
            return { ...r, client_version: { ...r.client_version, sections: r.client_version.sections.map((s) => (s.section_id === e.section.section_id ? e.section : s)) } };
          const has = r.sections.some((s) => s.section_id === e.section.section_id);
          return { ...r, sections: has ? r.sections.map((s) => (s.section_id === e.section.section_id ? e.section : s)) : [...r.sections, e.section] };
        });
        break;
      case "house_view_updated":
        setReport((r) => (r && r.report_id === e.report_id ? { ...r, house_view: e.house_view } : r));
        break;
      case "check_result":
        setReport((r) => (r && r.report_id === e.report_id ? { ...r, check: e.result, check_history: [...r.check_history, e.result] } : r));
        break;
      case "review_questions":
        if ("report_id" in e) setReport((r) => (r && r.report_id === e.report_id ? { ...r, review_questions: e.questions } : r));
        break;
      case "confirmation_required":
        setPendingCard({ action_id: e.action_id, ...e.card });
        break;
      case "message":
        pushChat("assistant", e.text);
        setNotice(e.text);
        break;
      case "error":
        setNotice(e.message);
        break;
    }
  };

  const stream = async (kind: keyof typeof PLANS, label: string, call: (h: (e: ResearchEvent) => void) => Promise<void>) => {
    if (!report) return;
    const turnId = seq.current++;
    setTurns((ts) => [...ts, { id: turnId, question: label, events: [] }]);
    const p = PLANS[kind];
    if (p.plan.length) {
      setProgress({ title: p.title, plan: p.plan, steps: [] });
      setSideTab("progress");
    }
    setBusy(true);
    setNotice("");
    try {
      await call(onEvent(turnId));
    } catch (err) {
      setNotice(`失敗：${(err as Error).message}`);
    } finally {
      setBusy(false);
      await loadReport(report.report_id);
      loadList();
      if (kind === "draft") setSideTab("check");
      if (kind === "review") setSideTab("review");
      if (kind === "client") setEdition("client");
    }
  };

  const run = (kind: StreamKind) => report && stream(kind, PLANS[kind].title, (h) => api.run(kind, report.report_id, h));

  const decide = (approve: boolean) => {
    if (!report || !pendingCard) return;
    setPendingCard(null);
    stream("decide", approve ? "（研究主管按下確認）" : "（研究主管按下取消）", (h) => api.decide(report.report_id, approve, "", h));
  };

  const saveView = async (sid: string, text: string) => {
    if (!report) return;
    try {
      const r = await api.patchSection(report.report_id, sid, { view: text });
      setReport(r);
      setNotice(`已儲存；重新檢查：BLOCK ${r.check?.block_count ?? 0}、WARN ${r.check?.warn_count ?? 0}`);
      loadList();
    } catch (e) {
      setNotice(`儲存失敗：${(e as Error).message}`);
      throw e;
    }
  };

  const newReport = async () => {
    try {
      const r = await api.create({ kind: "monthly", as_of: "2026-11-30" });
      setReportId(r.report_id);
      setReport(r);
      loadList();
      setNotice(`已開啟 ${r.report_id}（市場月報，基準日 ${r.as_of}）`);
    } catch (e) {
      setNotice(`建立失敗：${(e as Error).message}`);
    }
  };

  const askAi = async (text: string) => {
    if (!report) return;
    pushChat("user", text);
    setChatBusy(true);
    const turnId = seq.current++;
    setTurns((ts) => [...ts, { id: turnId, question: text, events: [] }]);
    try {
      await api.chat(report.report_id, text, (e) => {
        if (AGENT_TYPES.has(e.type)) setTurns((ts) => ts.map((t) => (t.id === turnId ? { ...t, events: [...t.events, e as AgentEvent] } : t)));
        if (e.type === "message") pushChat("assistant", e.text);
        if (e.type === "error") pushChat("error", e.message);
      });
    } catch (err) {
      pushChat("error", `連線錯誤：${(err as Error).message}`);
    } finally {
      setChatBusy(false);
    }
  };

  const jump = (sid: string) => {
    setEdition("advisor");
    setFocus("");
    window.setTimeout(() => setFocus(sid), 0);
  };

  const r = report;
  const next = r ? nextStep(r, role) : { text: "", key: "" as const };
  const stage = r ? stageOf(r) : 0;
  const locked = !!r?.locked;
  const hasDraft = !!r?.sections.length;
  const block = r?.check?.block_count ?? 0;
  const warn = r?.check?.warn_count ?? 0;
  const cv = r?.client_version;
  const btn = (key: StreamKind, label: string, enabled: boolean, why: string) => (
    <button key={key} className={next.key === key ? "rs-btn rs-btn-primary" : "rs-btn"} disabled={busy || !enabled || locked} title={enabled ? "" : why} onClick={() => run(key)}>
      {label}
    </button>
  );

  return (
    <div className="rs-page">
      <div className="rs-subbar">
        <span className="rs-subbar-title">投研報告 ／ {role === "supervisor" ? "研究主管" : role === "admin" ? "管理員" : "研究員"}</span>
        {r && (
          <span className="rs-status">
            <span className={`rs-chip-s ${block ? "bad" : warn ? "warn" : r.check ? "ok" : ""}`}>檢查 {r.check ? `B${block}・W${warn}` : "—"}</span>
            <span className={`rs-chip-s ${r.gates.high_open ? "bad" : r.review_questions.length ? "ok" : ""}`}>審稿 {r.review_questions.length ? `high 未處理 ${r.gates.high_open}` : "—"}</span>
            <span className={`rs-chip-s ${cv?.compliance_status === "signed" ? "ok" : cv?.compliance_status === "reviewing" ? "warn" : ""}`}>
              法遵 {cv ? (cv.compliance_status === "signed" ? cv.conclusion_label : cv.compliance_status === "reviewing" ? "審查中" : "未送") : "—"}
            </span>
            <span className={`rs-chip-s ${r.status === "published" ? "ok" : r.publish.pending_action ? "warn" : ""}`}>發布 {r.status === "published" ? "已發布" : r.publish.pending_action ? "待主管確認" : "未發布"}</span>
          </span>
        )}
        {demo && (
          <span className="rs-demo">
            示範資料
            <select value={role} onChange={(e) => setDemoRole(e.target.value as View)} aria-label="示範身分">
              <option value="advisor">研究員</option>
              <option value="supervisor">研究主管</option>
              <option value="admin">管理員</option>
            </select>
            <button className="rs-link" disabled={busy} onClick={() => { resetMock(); setTurns([]); setChat([]); setProgress(null); setReportId(""); setReport(null); ridRef.current = ""; loadList(); }}>重置</button>
          </span>
        )}
      </div>

      <div className="rs-layout">
        <aside className="rs-left">
          {canEdit && <button className="rs-btn rs-new" disabled={busy} onClick={newReport}>＋ 新報告</button>}
          <ul className="rs-reports">
            {list.map((x) => (
              <li key={x.report_id}>
                <button className={x.report_id === reportId ? "on" : ""} disabled={busy} onClick={() => setReportId(x.report_id)}>
                  <span className={`rs-dot ${x.status === "published" ? "pub" : x.status === "pending_publish" ? "wait" : "draft"}`} />
                  <b>{x.report_id}</b>
                  <span className="rs-rep-title">{x.title}</span>
                  <span className="rs-rep-meta">
                    {x.status_label}
                    {x.block_count ? <span className="sev sev-block">B{x.block_count}</span> : null}
                    {x.high_open ? <span className="rs-sev rs-sev-high">high {x.high_open}</span> : null}
                  </span>
                </button>
              </li>
            ))}
            {!list.length && <li className="muted rs-pad">沒有報告{demo ? "" : "（後端還沒接上時可在網址加 ?demo=1 看示範）"}</li>}
          </ul>
        </aside>

        <main className="rs-center">
          {r ? (
            <>
              <div className="rs-head">
                <div className="rs-head-row">
                  <h2>{r.report_id} 市場月報</h2>
                  <div className="rs-seg" role="tablist">
                    <button className={edition === "advisor" ? "on" : ""} onClick={() => setEdition("advisor")}>理專版</button>
                    <button className={edition === "client" ? "on" : ""} disabled={!cv} title={cv ? "" : "還沒產生客戶版"} onClick={() => setEdition("client")}>客戶版</button>
                  </div>
                </div>
                <ol className="rs-stepper">
                  {STAGES.map((s, i) => (
                    <li key={s} className={i < stage ? "done" : i === stage ? "now" : ""}>{i < stage ? "✓ " : ""}{s}</li>
                  ))}
                </ol>
                {canEdit && (
                  <div className="rs-actions">
                    {btn("draft", hasDraft ? "重新 AI 起草" : "AI 起草", r.status === "drafting" || r.status === "reviewing", "已進入法遵或發布階段")}
                    {btn("review", "AI 審稿", hasDraft && block === 0, block ? "先處理 BLOCK" : "先起草")}
                    {btn("client", "產生客戶版", hasDraft && block === 0 && r.review_questions.length > 0 && r.gates.high_open === 0, "先完成 AI 審稿並處理 high 題")}
                    {btn("publish", "送主管發布", r.gates.can_publish && !r.publish.pending_action, r.gates.reasons.join("；") || "已送出")}
                  </div>
                )}
                <div className={`rs-next${next.key ? " go" : ""}`}>{busy ? "AI 處理中…看右側進度" : `下一步：${next.text}`}</div>
                {canEdit && hasDraft && !r.gates.can_publish && r.status !== "published" && !r.publish.pending_action && r.gates.reasons.length > 0 && (
                  <div className="rs-why">
                    還不能送發布：{r.gates.reasons.join("；")}
                    {cv?.compliance_case_id && cv.compliance_status !== "signed" && (
                      <a href={href("compliance", { case: cv.compliance_case_id })}>到法遵檢核看案件 {cv.compliance_case_id} →</a>
                    )}
                  </div>
                )}
                {notice && <div className="rs-notice" onClick={() => setNotice("")}>{notice}</div>}
                {r.status === "published" && (
                  <div className="rs-published">
                    ✓ {r.publish.published_by} 於 {r.publish.published_at?.replace("T", " ").slice(0, 16)} 發布・已鎖定
                    {r.publish.kb_doc_id && <> ・知識庫 <a href={href("kb", { doc: r.publish.kb_doc_id })}>{r.publish.kb_doc_id}</a>・理專首頁公告已更新</>}
                  </div>
                )}
                {pendingCard && canConfirm && (
                  <ConfirmCard card={{ action_id: pendingCard.action_id, title: pendingCard.title, fields: pendingCard.fields, notice: pendingCard.notice }} busy={busy} onDecide={(ok) => decide(ok)} />
                )}
              </div>
              <div className="rs-doc-wrap">
                {hasDraft ? (
                  <ReportView report={r} edition={edition} editable={canEdit && !locked} busy={busy} focus={focus} onSaveView={saveView}
                    onRewrite={(sid, ins) => stream("rewrite", `重寫第 ${sid} 段：${ins}`, (h) => api.rewrite(r.report_id, sid, ins, h))} />
                ) : (
                  <div className="rs-blank">
                    <h3>{r.title}</h3>
                    <p>基準日 {r.as_of}。還沒有草稿。</p>
                    {canEdit && <button className="rs-btn rs-btn-primary" disabled={busy} onClick={() => run("draft")}>AI 起草</button>}
                    <p className="muted">事實有出處、數字由程式算、觀點由研究員負責；AI 先寫、審稿員先挑毛病、主管再發布。</p>
                  </div>
                )}
              </div>
            </>
          ) : (
            <div className="rs-blank"><p className="muted">選一份報告，或按「＋ 新報告」。</p></div>
          )}
        </main>

        <aside className="rs-right">
          <nav className="rs-tabs">
            {progress && <button className={sideTab === "progress" ? "on" : ""} onClick={() => setSideTab("progress")}>進度{busy ? "…" : ""}</button>}
            <button className={sideTab === "data" ? "on" : ""} onClick={() => setSideTab("data")}>資料</button>
            <button className={sideTab === "view" ? "on" : ""} onClick={() => setSideTab("view")}>
              觀點{r?.house_view.some((h) => !h.ok) ? <span className="dot dot-block" /> : null}
            </button>
            <button className={sideTab === "review" ? "on" : ""} onClick={() => setSideTab("review")}>
              審稿意見{r?.gates.high_open ? <span className="dot dot-block" /> : null}
            </button>
            <button className={sideTab === "check" ? "on" : ""} onClick={() => setSideTab("check")}>
              檢查{r?.check ? <span className={`dot ${block ? "dot-block" : warn ? "dot-warn" : "dot-ok"}`} /> : null}
            </button>
            <button className={sideTab === "steps" ? "on" : ""} onClick={() => setSideTab("steps")}>AI 步驟</button>
          </nav>
          <div className="rs-right-body">
            {sideTab === "progress" && progress && <ProgressList title={progress.title} plan={progress.plan} steps={progress.steps} running={busy} />}
            {r && sideTab === "data" && <DataTab report={r} />}
            {r && sideTab === "view" && (
              <HouseViewTab report={r} editable={canEdit && !locked && !busy}
                onSave={async (asset, body) => {
                  const nr = await api.patchHouseView(r.report_id, asset, body);
                  setReport(nr);
                  setNotice(`已更新觀點；重新檢查：BLOCK ${nr.check?.block_count ?? 0}`);
                  loadList();
                }} />
            )}
            {r && sideTab === "review" && (
              <ReviewTab report={r} editable={canEdit && !locked && !busy} onJump={jump}
                onAnswer={async (qid, text) => {
                  const nr = await api.answerQuestion(r.report_id, qid, text);
                  setReport(nr);
                  setNotice(`已回覆 ${qid}`);
                  loadList();
                }} />
            )}
            {r && sideTab === "check" && <CheckTab report={r} onJump={jump} />}
            {sideTab === "steps" && <StepsPanel turns={turns} demo={{ llm: demo ? "mock" : "bedrock", cloud: "mock" }} />}
          </div>
        </aside>
      </div>

      {r && (
        <div className={`rs-ask${askOpen ? " open" : ""}`}>
          {askOpen && (
            <div className="rs-ask-panel">
              <div className="rs-ask-head">
                <span>問 AI・目前：{r.report_id}{edition === "client" ? " 客戶版" : ""}</span>
                <button className="drawer-close" aria-label="關閉" onClick={() => setAskOpen(false)}>✕</button>
              </div>
              <ChatPanel items={chat} pending={[]} busy={chatBusy || busy} isBusiness={false} onSend={askAi} onDecide={() => undefined} onOpenCitation={() => undefined}
                samples={["為什麼加碼投資等級債？", "幫我把第 2 段觀點改溫和一點", "新興股的證據夠嗎？"]} placeholder="問這份報告的問題…" />
            </div>
          )}
          <button className="rs-ask-btn" onClick={() => setAskOpen((o) => !o)}>{askOpen ? "收起" : "問 AI"}</button>
        </div>
      )}
    </div>
  );
}
