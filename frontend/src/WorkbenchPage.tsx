// 模組頁的工作台（F-90）：原本 App.tsx 的工作台整段搬過來。流程由導覽決定（workflowId）、視角由登入決定（role）。
// 客戶清單、對話、右側分頁、確認卡、AWS 狀態列、主管覆核、審查部畫面全部照舊。
import { useCallback, useEffect, useRef, useState } from "react";
import { api, streamEvents } from "./api";
import { ChatPanel } from "./components/ChatPanel";
import { CitationDrawer } from "./components/CitationDrawer";
import { CloudStatusBar } from "./components/CloudStatusBar";
import { CompliancePanel } from "./components/CompliancePanel";
import { CreditCaseList } from "./components/CreditCaseList";
import { CreditDeptPanel } from "./components/CreditDeptPanel";
import { CustomerBar } from "./components/CustomerBar";
import { KnowledgePanel } from "./components/KnowledgePanel";
import { MeetingPanel } from "./components/MeetingPanel";
import { ProposalPanel } from "./components/ProposalPanel";
import { ReviewPanel } from "./components/ReviewPanel";
import { ReviewQuestionsPanel } from "./components/ReviewQuestionsPanel";
import { StepsPanel, type Turn } from "./components/StepsPanel";
import { WealthClientList } from "./components/WealthClientList";
import { href, type RouteName } from "./router";
import type {
  AgentEvent,
  ChatItem,
  Citation,
  CloudStatus,
  CreditCase,
  CustomerDetail,
  CustomerSummary,
  Health,
  MeetingState,
  PendingCard,
  EditableRow,
  Proposal,
  WealthClient,
  Workflow,
} from "./types";

const DEFAULT_CUSTOMER = "P001";
const DEFAULT_CLIENT = "W001";
const DEFAULT_CASE = "CR-001";
export type WorkflowId = "retail_demo" | "wealth_proposal" | "credit_memo";
export type ViewRole = "advisor" | "supervisor";
type SideTab = "steps" | "proposal" | "compliance" | "meeting" | "review";

/** 重置 Demo 後通知其他還掛著的工作台重建 session（後端重置會清掉所有 session） */
const RESET_EVENT = "workbench:reset";

const DEFAULT_ID: Record<WorkflowId, string> = {
  wealth_proposal: DEFAULT_CLIENT,
  credit_memo: DEFAULT_CASE,
  retail_demo: DEFAULT_CUSTOMER,
};
/** 工作台 → 路由名稱與網址參數名（#/wealth?customer=W003、#/credit?case=CR-002、#/retail?customer=P001） */
const ROUTE_OF: Record<WorkflowId, { name: RouteName; param: string }> = {
  wealth_proposal: { name: "wealth", param: "customer" },
  credit_memo: { name: "credit", param: "case" },
  retail_demo: { name: "retail", param: "customer" },
};

function subtitle(workflowId: WorkflowId, role: ViewRole): string {
  if (workflowId === "wealth_proposal") return `財管建議書 ／ ${role === "supervisor" ? "主管覆核" : "理專工作台"}`;
  if (workflowId === "credit_memo") return `授信報告 ／ ${role === "supervisor" ? "審查部" : "RM 工作台"}`;
  return "流程 R 個人銀行示範 ／ AI 銀行代理";
}

export interface WorkbenchProps {
  workflowId: WorkflowId;
  /** 視角：一般帳號由登入角色決定（me.view），管理員用副標列的「檢視身分」切 */
  role: ViewRole;
  /** 有給才顯示「檢視身分」下拉（管理員） */
  onRoleChange?: (role: ViewRole) => void;
  /** 網址指定的客戶／案件（#/wealth?customer=W003、#/credit?case=CR-002）；變了就切過去 */
  initialCustomer?: string;
  /** 出處抽屜「看整份文件」：跳到知識庫頁（#/kb?doc=...&hl=...）；沒給就用工作台內的知識庫分頁 */
  onOpenKb?: (docId: string, highlight: string) => void;
}

export default function WorkbenchPage({ workflowId, role, onRoleChange, initialCustomer, onOpenKb }: WorkbenchProps) {
  const [health, setHealth] = useState<Health | null>(null);
  const [workflows, setWorkflows] = useState<Workflow[]>([]);
  const [customers, setCustomers] = useState<CustomerSummary[]>([]);
  const [wealthClients, setWealthClients] = useState<WealthClient[]>([]);
  const [creditCases, setCreditCases] = useState<CreditCase[]>([]);
  const [customerId, setCustomerId] = useState(initialCustomer || DEFAULT_ID[workflowId]);
  const [detail, setDetail] = useState<CustomerDetail | null>(null);
  const [sessionId, setSessionId] = useState("");
  const [items, setItems] = useState<ChatItem[]>([]);
  const [turns, setTurns] = useState<Turn[]>([]);
  const [pending, setPending] = useState<PendingCard[]>([]);
  const [busy, setBusy] = useState(false);
  const [citation, setCitation] = useState<Citation | null>(null);
  const [tab, setTab] = useState<"chat" | "kb">("chat");
  const [kbDoc, setKbDoc] = useState({ docId: "KB-POL-01", highlight: "" });
  const [proposal, setProposal] = useState<Proposal | null>(null);
  const [sideTab, setSideTab] = useState<SideTab>("steps");
  const [notice, setNotice] = useState("");
  const [cloud, setCloud] = useState<CloudStatus | null>(null);
  const [meeting, setMeeting] = useState<MeetingState>({});
  const nextId = useRef(1);
  const customerRef = useRef(customerId);
  customerRef.current = customerId;
  const wealth = workflowId === "wealth_proposal";
  const credit = workflowId === "credit_memo";
  const ws = wealth || credit; // 行員工作台版面（流程 A、B 共用）

  const refreshDetail = useCallback(
    (id: string, wf: WorkflowId) => (wf === "retail_demo" ? api.customer(id).then(setDetail).catch(() => setDetail(null)) : setDetail(null)),
    [],
  );

  const push = (role: ChatItem["role"], text: string, citations?: Citation[]) =>
    setItems((prev) => [...prev, { id: nextId.current++, role, text, citations }]);

  const startSession = useCallback(
    async (id: string, wf: WorkflowId) => {
      const { session_id } = await api.createSession(id, wf);
      setSessionId(session_id);
      setItems([]);
      setTurns([]);
      setPending([]);
      setCitation(null);
      setProposal(null);
      setMeeting({});
      setNotice("");
      setSideTab("steps");
      refreshDetail(id, wf);
    },
    [refreshDetail],
  );

  /** 建 session；網址指定的客戶建不起來（不存在或沒權限）時改用預設客戶 */
  const openSession = useCallback(
    (id: string) =>
      startSession(id, workflowId).catch((err: Error) => {
        const fallback = DEFAULT_ID[workflowId];
        if (id !== fallback) {
          setCustomerId(fallback);
          return startSession(fallback, workflowId).catch((e: Error) => push("error", `連線錯誤：${e.message}`));
        }
        push("error", `連線錯誤：${err.message}`);
      }),
    [startSession, workflowId],
  );

  useEffect(() => {
    api.health().then(setHealth).catch(() => setHealth(null));
    api.workflows().then(setWorkflows).catch(() => setWorkflows([]));
    api.cloudStatus().then(setCloud).catch(() => setCloud(null));
    if (workflowId === "retail_demo") api.customers().then(setCustomers).catch(() => setCustomers([]));
    if (wealth) api.wealthClients().then(setWealthClients).catch(() => setWealthClients([]));
    if (credit) api.creditCases().then(setCreditCases).catch(() => setCreditCases([]));
    openSession(customerRef.current);
  }, [openSession]);

  // 網址指定的客戶變了（例如首頁「我的待辦」點進來）→ 切過去；跟目前一樣就不動（從知識庫按上一頁回來時對話還在）
  useEffect(() => {
    if (!initialCustomer || initialCustomer === customerRef.current) return;
    setCustomerId(initialCustomer);
    openSession(initialCustomer);
  }, [initialCustomer, openSession]);

  // 其他工作台按了「重置 Demo」→ 後端 session 都清掉了，這裡也重建
  useEffect(() => {
    const onReset = (e: Event) => {
      if ((e as CustomEvent<WorkflowId>).detail === workflowId) return;
      openSession(customerRef.current);
    };
    window.addEventListener(RESET_EVENT, onReset);
    return () => window.removeEventListener(RESET_EVENT, onReset);
  }, [openSession, workflowId]);

  // 視角切換（管理員「檢視身分」，原本的 switchRole）：關掉出處抽屜；切回理專時重抓建議書（主管可能剛核准或退回）
  const prevRole = useRef(role);
  useEffect(() => {
    if (prevRole.current === role) return;
    prevRole.current = role;
    setCitation(null);
    if (role === "advisor" && proposal)
      (proposal.kind === "credit" ? api.creditReport : api.proposal)(proposal.proposal_id).then(setProposal).catch(() => undefined);
  }, [role]);

  const handleEvent = (turnId: number) => (e: AgentEvent) => {
    if (e.type === "proposal_updated") {
      setProposal(e.proposal);
      return;
    }
    setTurns((prev) => prev.map((t) => (t.id === turnId ? { ...t, events: [...t.events, e] } : t)));
    if (e.type === "tool_result" && e.ok && e.tool === "transcribe_meeting")
      setMeeting((m) => ({ ...m, transcript: e.result as MeetingState["transcript"] }));
    if (e.type === "tool_result" && e.ok && e.tool === "summarize_meeting") {
      setMeeting((m) => ({ ...m, summary: e.result as MeetingState["summary"] }));
      setSideTab("meeting");
    }
    if (e.type === "review_questions") setSideTab("review");
    if (e.type === "message") push("assistant", e.text, e.citations);
    if (e.type === "error") push("error", e.message);
    if (e.type === "confirmation_required")
      setPending((prev) => [...prev, { action_id: e.action_id, ...e.card }]);
  };

  const run = async (turnId: number, url: string, body: unknown) => {
    setBusy(true);
    try {
      await streamEvents(url, body, handleEvent(turnId));
    } catch (err) {
      push("error", `連線錯誤：${(err as Error).message}`);
    } finally {
      setBusy(false);
      refreshDetail(customerId, workflowId);
      api.cloudStatus().then(setCloud).catch(() => undefined);
      if (credit) api.creditCases().then(setCreditCases).catch(() => undefined);
    }
  };

  const send = (text: string) => {
    push("user", text);
    setPending([]);
    const turnId = nextId.current++;
    setTurns((prev) => [...prev, { id: turnId, question: text, events: [] }]);
    run(turnId, "/api/chat", { session_id: sessionId, message: text });
  };

  const decide = (actionId: string, approve: boolean, edits?: { rows: EditableRow[] }) => {
    setPending((prev) => prev.filter((p) => p.action_id !== actionId));
    push("user", approve ? "（按下確認）" : "（按下取消）");
    const turnId = turns.length ? turns[turns.length - 1].id : nextId.current++;
    run(turnId, `/api/actions/${actionId}`, { session_id: sessionId, approve, ...(approve && edits ? { edits } : {}) });
  };

  // 上傳（F-31／F-32）：音檔 → 請 Agent 轉逐字稿並整理；圖片／PDF → 請 Agent 判讀（F-31）
  const upload = async (file: File) => {
    try {
      const info = await api.upload(file, sessionId);
      if (info.kind === "audio") {
        setMeeting({ upload: info });
        send(`幫我整理這段面談錄音（檔案 ${info.file_id}）`);
      } else {
        send(`幫我判讀這份文件（檔案 ${info.file_id}，${info.filename}）`);
      }
    } catch (err) {
      push("error", `上傳失敗：${(err as Error).message}`);
    }
  };

  const switchCustomer = (id: string) => {
    setCustomerId(id);
    customerRef.current = id;
    startSession(id, workflowId);
    // 網址跟著目前客戶（replace，不多一筆上一頁）：從知識庫按上一頁回來、重新整理都還是這位
    const r = ROUTE_OF[workflowId];
    window.location.replace(href(r.name, { [r.param]: id }));
  };

  const reset = async () => {
    await api.reset();
    await startSession(customerId, workflowId);
    window.dispatchEvent(new CustomEvent(RESET_EVENT, { detail: workflowId }));
  };

  const openDoc = (docId: string, highlight = "") => {
    if (onOpenKb) {
      onOpenKb(docId, highlight);
      return;
    }
    setKbDoc({ docId, highlight });
    setTab("kb");
  };

  const isBusiness = customers.find((c) => c.customer_id === customerId)?.type === "business";
  const wf = workflows.find((w) => w.workflow_id === workflowId);
  const client = wealthClients.find((c) => c.customer_id === customerId);
  const creditCase = creditCases.find((c) => c.case_id === customerId);
  const latest = proposal?.compliance_history[proposal.compliance_history.length - 1];

  return (
    <div className="app shell-workbench">
      <CustomerBar
        customers={customers}
        customerId={customerId}
        detail={detail}
        health={health}
        busy={busy}
        onSwitch={switchCustomer}
        onReset={reset}
        workflowId={workflowId}
        title={subtitle(workflowId, role)}
        role={role}
        onRole={onRoleChange}
      />
      {ws && (
        <CloudStatusBar status={cloud} health={health} busy={busy}
          onRefresh={() => api.cloudRefresh().then(setCloud).catch(() => undefined)} />
      )}
      <nav className="tabs">
        <button className={tab === "chat" ? "active" : ""} onClick={() => setTab("chat")}>
          {ws ? "工作台" : "對話"}
        </button>
        <button className={tab === "kb" ? "active" : ""} onClick={() => setTab("kb")}>
          知識庫
        </button>
        {credit && role === "advisor" && creditCase && (
          <span className="tab-context">
            目前案件：<b>{creditCase.case_id} {creditCase.borrower_name}</b>・{creditCase.purpose_text}・{creditCase.status_label}
          </span>
        )}
        {wealth && role === "advisor" && client && (
          <span className="tab-context">
            目前客戶：<b>{client.name}</b>・{client.age} 歲・{client.risk_profile}型
          </span>
        )}
      </nav>
      {tab === "kb" && (
        <KnowledgePanel docId={kbDoc.docId} highlight={kbDoc.highlight} onSelect={(docId) => setKbDoc({ docId, highlight: "" })} />
      )}
      {tab === "chat" && credit && role === "supervisor" && (
        <div className="layout review-wrap">
          <CreditDeptPanel onOpenCitation={setCitation}
            onDecided={(p) => { if (proposal?.proposal_id === p.proposal_id) setProposal(p); }} />
          {citation && (
            <CitationDrawer citation={citation} onClose={() => setCitation(null)} onOpenDoc={(docId, h) => openDoc(docId, h)} />
          )}
        </div>
      )}
      {tab === "chat" && wealth && role === "supervisor" && (
        <div className="layout review-wrap">
          <ReviewPanel onOpenCitation={setCitation} onOpenDoc={(d) => openDoc(d)}
            onDecided={(p) => { if (proposal?.proposal_id === p.proposal_id) setProposal(p); }} />
          {citation && (
            <CitationDrawer citation={citation} onClose={() => setCitation(null)} onOpenDoc={(docId, h) => openDoc(docId, h)} />
          )}
        </div>
      )}
      <div className={`layout${ws ? " layout-wealth" : ""}`} hidden={tab !== "chat" || (ws && role === "supervisor")}>
        {credit && <CreditCaseList cases={creditCases} selected={customerId} busy={busy} onSelect={switchCustomer} />}
        {wealth && <WealthClientList clients={wealthClients} selected={customerId} busy={busy} onSelect={switchCustomer} />}
        <ChatPanel
          items={items}
          pending={pending}
          busy={busy}
          isBusiness={isBusiness}
          onSend={send}
          onDecide={decide}
          onOpenCitation={setCitation}
          samples={wealth ? [...(wf?.samples ?? []), "送出覆核"] : credit ? wf?.samples : undefined}
          placeholder={wealth ? "例如：幫我準備這位客戶下週面談的建議書" : credit ? "例如：幫我做這件的授信報告" : undefined}
          onUpload={wealth ? upload : undefined}
        />
        <div className="side">
          {ws && (
            <nav className="side-tabs">
              <button className={sideTab === "steps" ? "active" : ""} onClick={() => setSideTab("steps")}>
                步驟
              </button>
              <button className={sideTab === "proposal" ? "active" : ""} onClick={() => setSideTab("proposal")}>
                {credit ? "報告" : "建議書"}{proposal ? `（${proposal.status_label}）` : ""}
              </button>
              {credit ? (
                <button className={sideTab === "review" ? "active" : ""} onClick={() => setSideTab("review")}>
                  審查員提問
                  {proposal?.review_questions?.some((q) => q.severity === "high" && !q.answer) ? <span className="dot dot-block" /> : null}
                </button>
              ) : (
                <button className={sideTab === "meeting" ? "active" : ""} onClick={() => setSideTab("meeting")}>
                  面談紀錄
                  {meeting.summary?.kyc_gaps.length ? <span className="dot dot-warn" /> : null}
                </button>
              )}
              <button className={sideTab === "compliance" ? "active" : ""} onClick={() => setSideTab("compliance")}>
                合規檢查
                {latest && (
                  <span className={`dot ${latest.block_count ? "dot-block" : latest.warn_count ? "dot-warn" : "dot-ok"}`} />
                )}
              </button>
            </nav>
          )}
          {notice && ws && <div className="notice" onClick={() => setNotice("")}>{notice}</div>}
          {(!ws || sideTab === "steps") && (
            <StepsPanel turns={turns} demo={{ llm: health?.llm_provider ?? "mock", cloud: cloud?.mode ?? "mock" }} />
          )}
          {ws && sideTab === "proposal" && (
            <div className="side-scroll">
              <ProposalPanel proposal={proposal} onOpenCitation={setCitation}
                emptyText={credit ? "還沒有授信報告。選一個案件，請 Agent「幫我做這件的授信報告」。" : undefined}
                onChanged={(p, msg) => { setProposal(p); setNotice(msg); }} />
            </div>
          )}
          {wealth && sideTab === "meeting" && (
            <div className="side-scroll">
              <MeetingPanel meeting={meeting} />
            </div>
          )}
          {credit && sideTab === "review" && (
            <div className="side-scroll">
              <ReviewQuestionsPanel proposal={proposal} onChanged={(p, msg) => { setProposal(p); setNotice(msg); }} />
            </div>
          )}
          {ws && sideTab === "compliance" && (
            <div className="side-scroll">
              <CompliancePanel proposal={proposal} onOpenDoc={(d) => openDoc(d)} />
            </div>
          )}
          {citation && (
            <CitationDrawer citation={citation} onClose={() => setCitation(null)} onOpenDoc={(docId, h) => openDoc(docId, h)} />
          )}
        </div>
      </div>
    </div>
  );
}
