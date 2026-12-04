// C1 文件審查（README 15.2.1）：左＝案件清單＋送審；中＝主要按鈕＋文件預覽（標色）＋版本比較；右＝摘要條＋分頁卡片。
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { CitationDrawer } from "../components/CitationDrawer";
import { ConfirmCard } from "../components/ConfirmCard";
import { StepsPanel, type Turn } from "../components/StepsPanel";
import type { AgentEvent, Citation, PendingCard } from "../types";
import { CpError, type CpClient, type CpEvent } from "./cpApi";
import { DocView, type Focus } from "./DocView";
import { FindingCard } from "./FindingCard";
import { findingMarks } from "./highlight";
import {
  advance, AskDrawer, C1_STEPS, CONCLUSION, conclusionClass, DEPTS, DiffView, DOC_TYPE, initSteps, Progress, PURPOSES, SevPill, STATUS,
  TOOL_STEP, type StepState,
} from "./parts";
import type { Conclusion, CpFinding, ReviewCase, VersionDiff } from "./types";

type RightTab = "findings" | "warnings" | "products" | "opinion" | "steps";
const SEV_ORDER = { BLOCK: 0, WARN: 1, INFO: 2 } as const;
const CP_ONLY = new Set(["review_progress", "finding_added", "finding_updated", "opinion_updated", "obligations_updated", "coverage_updated"]);
export const isAgentEvent = (e: CpEvent): e is AgentEvent => !CP_ONLY.has(e.type);

/** 這一版的發現：有標這一版的就用；沒有的話用不超過這一版的最新一批 */
function findingsOf(k: ReviewCase, v: number): { list: CpFinding[]; from: number | null } {
  const vs = k.findings.map((f) => f.version).filter((x) => x <= v);
  if (!vs.length) return { list: [], from: null };
  const use = Math.max(...vs);
  return { list: k.findings.filter((f) => f.version === use), from: use };
}

export function ReviewTab({ client, caseId, onSelect, view, llm, onOpenKb }: {
  client: CpClient;
  caseId: string;
  onSelect: (id: string) => void;
  view: "advisor" | "supervisor" | "admin";
  llm: string;
  onOpenKb: (docId: string, hl: string) => void;
}) {
  const [cases, setCases] = useState<ReviewCase[]>([]);
  const [kase, setKase] = useState<ReviewCase | null>(null);
  const [viewNo, setViewNo] = useState(0);
  const [diff, setDiff] = useState<VersionDiff | null>(null);
  const [running, setRunning] = useState(false);
  const [busy, setBusy] = useState(false);
  const [steps, setSteps] = useState<StepState[]>(initSteps(7));
  const [showProgress, setShowProgress] = useState(false);
  const [tab, setTab] = useState<RightTab>("findings");
  const [active, setActive] = useState("");
  const [focus, setFocus] = useState<Focus | null>(null);
  const [cardScroll, setCardScroll] = useState(0);
  const [citation, setCitation] = useState<Citation | null>(null);
  const [turns, setTurns] = useState<Turn[]>([]);
  const [card, setCard] = useState<PendingCard | null>(null);
  const [submitOpen, setSubmitOpen] = useState(false);
  const [conclusion, setConclusion] = useState<Conclusion>("conditional");
  const [comment, setComment] = useState("");
  const [msg, setMsg] = useState<{ kind: "ok" | "err" | "info"; text: string } | null>(null);
  const [showNew, setShowNew] = useState(false);
  const [askOpen, setAskOpen] = useState(false);
  const [error, setError] = useState("");
  const nextTurn = useRef(1);
  const kaseRef = useRef(kase);
  kaseRef.current = kase;

  const loadCases = useCallback(() => client.cases().then(setCases).catch((e: Error) => setError(e.message)), [client]);
  const loadCase = useCallback(
    (id: string) =>
      client.getCase(id).then((k) => {
        setKase(k);
        setCases((prev) => prev.map((c) => (c.case_id === k.case_id ? k : c)));
        return k;
      }),
    [client],
  );

  useEffect(() => {
    setError("");
    loadCases();
  }, [loadCases]);

  // 網址沒指定案件 → 選第一件
  useEffect(() => {
    if (!caseId && cases.length) onSelect(cases[0].case_id);
  }, [caseId, cases, onSelect]);

  useEffect(() => {
    if (!caseId) return;
    setKase(null);
    setDiff(null);
    setCard(null);
    setSubmitOpen(false);
    setMsg(null);
    setActive("");
    setCitation(null);
    setShowProgress(false);
    setTab("findings");
    loadCase(caseId).then((k) => setViewNo(k.version_no)).catch((e: Error) => setError(e.message));
  }, [caseId, loadCase]);

  // 點文件上的標記 → 右邊捲到卡片
  useEffect(() => {
    if (cardScroll && active) document.getElementById(`cp-card-${active}`)?.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }, [cardScroll]);

  const newTurn = (question: string) => {
    const id = nextTurn.current++;
    setTurns((prev) => [...prev, { id, question, events: [] }]);
    return id;
  };

  const errors = useRef<string[]>([]);
  const handle = (turnId: number) => (e: CpEvent) => {
    if (isAgentEvent(e)) setTurns((prev) => prev.map((t) => (t.id === turnId ? { ...t, events: [...t.events, e] } : t)));
    setSteps((prev) => advance(prev, e, TOOL_STEP));
    if (e.type === "finding_added" || e.type === "finding_updated")
      setKase((k) => (k ? { ...k, findings: [...k.findings.filter((x) => x.finding_id !== e.finding.finding_id), e.finding] } : k));
    if (e.type === "opinion_updated") setKase(e.case);
    if (e.type === "confirmation_required") setCard({ action_id: e.action_id, ...e.card });
    if (e.type === "error") errors.current.push(e.message);
  };

  const refresh = async (id: string) => {
    await loadCase(id).catch(() => undefined);
    loadCases();
  };

  const runAI = async () => {
    if (!kase) return;
    const id = kase.case_id;
    setRunning(true);
    setShowProgress(true);
    setSteps(initSteps(7));
    setTab("findings");
    setMsg(null);
    setDiff(null);
    setViewNo(kase.version_no);
    errors.current = [];
    try {
      await client.run(id, handle(newTurn(`AI 初審 ${id}`)));
      setSteps((s) => s.map(() => "done"));
    } catch (e) {
      setMsg({ kind: "err", text: `AI 初審失敗：${(e as Error).message}` });
    } finally {
      setRunning(false);
      await refresh(id);
      if (errors.current.length) setMsg({ kind: "err", text: errors.current.join("；") });
      window.setTimeout(() => setShowProgress(false), 700);
    }
  };

  const decideFinding = async (f: CpFinding, body: { decision: "accept" | "edit" | "reject" | "pending"; text?: string; reason?: string }) => {
    if (!kase) return false;
    setBusy(true);
    try {
      const k = await client.decide(kase.case_id, f.finding_id, body);
      setKase(k);
      setCases((prev) => prev.map((c) => (c.case_id === k.case_id ? k : c)));
      return true;
    } catch (e) {
      setMsg({ kind: "err", text: (e as Error).message });
      return false;
    } finally {
      setBusy(false);
    }
  };

  const revise = async () => {
    if (!kase) return;
    setBusy(true);
    setMsg(null);
    try {
      const before = kase.version_no;
      const k = await client.revise(kase.case_id);
      setKase(k);
      setViewNo(k.version_no);
      loadCases();
      setMsg({ kind: "ok", text: `已產生 v${k.version_no}，並自動重新檢查` });
      if (k.version_no > before) setDiff(await client.diff(k.case_id, before, k.version_no));
    } catch (e) {
      setMsg({ kind: "err", text: `產生修訂稿失敗：${(e as Error).message}` });
    } finally {
      setBusy(false);
    }
  };

  const toggleCompare = async () => {
    if (!kase) return;
    if (diff) {
      setDiff(null);
      return;
    }
    const nos = kase.versions.map((v) => v.no);
    const to = viewNo > nos[0] ? viewNo : nos[nos.length - 1];
    const from = nos[Math.max(0, nos.indexOf(to) - 1)];
    try {
      setDiff(await client.diff(kase.case_id, from, to));
    } catch (e) {
      setMsg({ kind: "err", text: `比較失敗：${(e as Error).message}` });
    }
  };

  const signer = view !== "advisor";
  const openSubmit = () => {
    if (!kase) return;
    setConclusion((kase.opinion.chosen ?? kase.opinion.suggested ?? "conditional") as Conclusion);
    setComment(kase.opinion.comment ?? "");
    setSubmitOpen(true);
    setMsg(null);
  };

  const submit = async () => {
    if (!kase) return;
    const id = kase.case_id;
    setBusy(true);
    setCard(null);
    errors.current = [];
    try {
      await client.submit(id, { conclusion, comment: comment.trim() }, handle(newTurn(`送主管核決 ${id}：${CONCLUSION[conclusion]}`)));
      setSubmitOpen(false);
      if (errors.current.length) setMsg({ kind: "err", text: errors.current.join("；") });
    } catch (e) {
      setMsg({ kind: "err", text: `送出失敗：${(e as Error).message}` });
    } finally {
      setBusy(false);
      await refresh(id);
    }
  };

  const decideCard = async (approve: boolean) => {
    if (!kase || !card) return;
    const id = kase.case_id;
    const sid = kaseRef.current?.session_id ?? "";
    setBusy(true);
    errors.current = [];
    try {
      await client.action(card.action_id, sid, approve, handle(turns.length ? turns[turns.length - 1].id : newTurn("確認")));
      setCard(null);
      if (errors.current.length) {
        const text = errors.current.join("；");
        setMsg({ kind: "err", text: !signer || /主管|權限|403/.test(text) ? `需要法遵主管核決（${text}）` : text });
      } else {
        setMsg(approve ? { kind: "ok", text: "已核決，意見書生效並鎖定" } : { kind: "info", text: "已取消送出" });
      }
    } catch (e) {
      const err = e as CpError;
      if (err.status === 403 || !signer) {
        setCard(null);
        setMsg({ kind: "info", text: "需要法遵主管核決：已列入主管的「待核決」，請法遵主管登入後按「核決」。" });
      } else {
        setMsg({ kind: "err", text: err.message });
      }
    } finally {
      setBusy(false);
      await refresh(id);
    }
  };

  const openBasis = (id: string) => client.passage(id).then(setCitation);
  const pickMark = (id: string) => {
    setActive(id);
    setTab("findings");
    setCardScroll((n) => n + 1);
  };
  const focusFinding = (id: string) => {
    setActive(id);
    setDiff(null);
    setFocus((f) => ({ id, n: (f?.n ?? 0) + 1 }));
  };

  const version = kase?.versions.find((v) => v.no === viewNo) ?? kase?.versions[kase.versions.length - 1];
  const cur = useMemo(() => (kase && version ? findingsOf(kase, version.no) : { list: [], from: null }), [kase, version]);
  const sorted = useMemo(() => [...cur.list].sort((a, b) => SEV_ORDER[a.severity] - SEV_ORDER[b.severity] || a.page - b.page), [cur.list]);
  const marks = useMemo(() => findingMarks(cur.list), [cur.list]);
  const blocks = cur.list.filter((f) => f.severity === "BLOCK" && f.decision !== "reject").length;
  const warns = cur.list.filter((f) => f.severity === "WARN" && f.decision !== "reject").length;
  const handled = cur.list.filter((f) => f.decision !== "pending").length;
  const pendingCount = cur.list.length - handled;
  const locked = !!kase?.locked;
  const latest = !!kase && viewNo === kase.version_no;
  const canRevise = !!kase && !locked && latest && kase.status !== "pending" && cur.list.some((f) => (f.decision === "accept" || f.decision === "edit") && f.version === kase.version_no);
  const awaiting = kase?.status === "awaiting_sign";
  const canSubmit = !!kase && !locked && (kase.status === "ai_done" || (awaiting && signer));
  const op = kase?.opinion;

  return (
    <div className="cp-three">
      {/* ---------- 左：案件清單 ---------- */}
      <aside className="cp-col cp-left">
        <button className="cp-btn cp-btn-primary cp-new" onClick={() => setShowNew(!showNew)}>＋ 送審新文件</button>
        {showNew && <NewCaseForm client={client} onDone={(k) => { setShowNew(false); loadCases(); onSelect(k.case_id); }} />}
        {error && <p className="cp-msg cp-msg-err">{error}</p>}
        <ul className="cp-list">
          {cases.map((c) => (
            <li key={c.case_id}>
              <button className={`cp-item${c.case_id === caseId ? " on" : ""}`} onClick={() => onSelect(c.case_id)}>
                <span className="cp-item-top"><b>{c.case_id}</b><span className="cp-item-title">{c.title}</span></span>
                <span className="cp-item-sub">
                  <span className="cp-tag">{DOC_TYPE[c.doc_type] ?? c.doc_type}</span>
                  {c.submitter_dept}
                </span>
                <span className="cp-item-sub">
                  <span className={`cp-status cp-status-${c.status}`}>{STATUS[c.status]}{c.status === "signed" && c.opinion.chosen ? `：${CONCLUSION[c.opinion.chosen]}` : ""}</span>
                  {c.status !== "pending" && (
                    <span className="cp-dots">
                      <i className="dot dot-block" />B{c.block_count} <i className="dot dot-warn" />W{c.warn_count}
                    </span>
                  )}
                </span>
              </button>
            </li>
          ))}
        </ul>
      </aside>

      {/* ---------- 中：文件 ---------- */}
      <section className="cp-col cp-mid">
        {kase && version ? (
          <>
            <div className="cp-mid-head">
              <div className="cp-doc-title">
                <b>{kase.case_id}</b> {kase.title}
                <span className="muted">（{kase.submitter_dept}・{kase.purpose}）</span>
              </div>
              <div className="cp-seg">
                {kase.versions.map((v) => (
                  <button key={v.no} className={v.no === viewNo && !diff ? "on" : ""} onClick={() => { setViewNo(v.no); setDiff(null); }} title={v.note}>v{v.no}</button>
                ))}
                <button className={diff ? "on" : ""} disabled={kase.versions.length < 2} onClick={toggleCompare}>比較</button>
              </div>
            </div>
            <div className="cp-actions">
              <button className="cp-btn cp-btn-primary cp-btn-lg" disabled={locked || running || busy} onClick={runAI}>
                {running ? "AI 初審中…" : "AI 初審"}
              </button>
              <button className="cp-btn cp-btn-lg" disabled={!canRevise || running || busy} onClick={revise}
                title={canRevise ? "" : "先在卡片上「採納」或「自己改」"}>產生修訂稿</button>
              <button className="cp-btn cp-btn-lg" disabled={!canSubmit || running || busy} onClick={openSubmit}>
                {awaiting ? (signer ? "核決" : "待主管核決") : "送主管核決"}
              </button>
              {locked && <span className="cp-lock">🔒 已核決鎖定</span>}
            </div>
            {submitOpen && (
              <div className="cp-submit">
                <div className="cp-submit-row">
                  <span className="muted">結論</span>
                  <div className="cp-seg">
                    {(["approve", "conditional", "reject"] as Conclusion[]).map((c) => (
                      <button key={c} className={conclusion === c ? "on" : ""} onClick={() => setConclusion(c)}>
                        {CONCLUSION[c]}{op?.suggested === c ? "（建議）" : ""}
                      </button>
                    ))}
                  </div>
                </div>
                <textarea rows={2} value={comment} onChange={(e) => setComment(e.target.value)}
                  placeholder={op?.suggested && conclusion !== op.suggested ? "跟建議結論不同，請寫理由（必填）" : "意見（選填）"} />
                {pendingCount > 0 && <p className="cp-note">還有 {pendingCount} 條沒處理</p>}
                <div className="cp-row">
                  <button className="cp-btn" onClick={() => setSubmitOpen(false)}>取消</button>
                  <button className="cp-btn cp-btn-primary" disabled={busy || (!!op?.suggested && conclusion !== op.suggested && !comment.trim())} onClick={submit}>
                    {awaiting && signer ? "送出核決" : "送出"}
                  </button>
                </div>
              </div>
            )}
            {card && (
              <div className="cp-card-confirm">
                <ConfirmCard card={card} busy={busy} onDecide={(ok) => decideCard(ok)} />
                {!signer && <p className="cp-note">確認需要法遵主管身分。</p>}
              </div>
            )}
            {msg && <div className={`cp-msg cp-msg-${msg.kind}`} onClick={() => setMsg(null)}>{msg.text}</div>}
            <div className="cp-mid-body">
              {diff ? (
                <DiffView diff={diff} />
              ) : (
                <DocView kase={kase} version={version} client={client} marks={marks} focus={focus} active={active} onPick={pickMark} />
              )}
            </div>
            <div className="cp-legend muted">
              <span className="cp-mark cp-mark-block">BLOCK</span><span className="cp-mark cp-mark-warn">WARN</span>
              滑鼠移上去看規則，點一下看卡片
            </div>
          </>
        ) : (
          <p className="muted cp-pad">{caseId ? "讀取中…" : "從左邊選一件"}</p>
        )}
      </section>

      {/* ---------- 右：檢核結果 ---------- */}
      <section className="cp-col cp-right">
        {kase && (
          <div className="cp-summary">
            <div className={`cp-concl ${conclusionClass(kase.status === "signed" ? op?.chosen : op?.suggested)}`}>
              <small>{kase.status === "signed" ? "已核決" : "建議結論"}</small>
              {kase.status === "signed" ? op?.chosen_label || CONCLUSION[op?.chosen ?? "approve"] : op?.suggested ? op.suggested_label || CONCLUSION[op.suggested] : "—"}
            </div>
            <div className="cp-counts">
              <span><SevPill s="BLOCK" /> {blocks}</span>
              <span><SevPill s="WARN" /> {warns}</span>
              <span className="muted">已處理 {handled}／{cur.list.length}</span>
            </div>
          </div>
        )}
        <nav className="side-tabs cp-tabs">
          {([["findings", "發現事項"], ["warnings", "必要警語"], ["products", "商品核對"], ["opinion", "意見書"], ["steps", "AI 步驟"]] as [RightTab, string][]).map(([k, l]) => (
            <button key={k} className={tab === k ? "active" : ""} onClick={() => { setTab(k); setShowProgress(false); }}>{l}</button>
          ))}
        </nav>
        <div className="cp-right-body">
          {showProgress ? (
            <Progress title={`AI 初審 ${kase?.case_id ?? ""}`} labels={C1_STEPS} steps={steps} />
          ) : !kase ? null : tab === "findings" ? (
            <div className="cp-cards">
              {kase.status === "pending" && !cur.list.length && <p className="muted cp-pad">按「AI 初審」開始。</p>}
              {kase.status !== "pending" && !cur.list.length && <p className="muted cp-pad">這一版沒有發現事項。</p>}
              {cur.from !== null && version && cur.from !== version.no && <p className="cp-note">以下是 v{cur.from} 的發現</p>}
              {sorted.map((f) => (
                <FindingCard key={f.finding_id} f={f} active={active === f.finding_id} locked={locked || !latest} busy={busy || running}
                  onFocus={() => focusFinding(f.finding_id)} onDecide={(b) => decideFinding(f, b)} onBasis={openBasis} />
              ))}
              {kase.unverified.length > 0 && (
                <details className="cp-unverified">
                  <summary>未驗證的 AI 意見（{kase.unverified.length}）</summary>
                  {kase.unverified.map((u, i) => (
                    <div key={i} className="cp-unv">
                      <div>「{u.quote}」{u.explanation}</div>
                      <div className="muted">沒通過：{u.error}</div>
                    </div>
                  ))}
                </details>
              )}
            </div>
          ) : tab === "warnings" ? (
            <ul className="cp-checks">
              {!kase.warnings_check.length && <li className="muted">按「AI 初審」後顯示。</li>}
              {kase.warnings_check.map((w, i) => (
                <li key={i} className={w.ok ? "ok" : "bad"}>
                  <span className="cp-check-icon">{w.ok ? "✓" : "✗"}</span>{w.text}<span className="muted"> {w.rule_id}</span>
                </li>
              ))}
            </ul>
          ) : tab === "products" ? (
            <ProductTable kase={kase} />
          ) : tab === "opinion" ? (
            <OpinionPreview kase={kase} findings={sorted} />
          ) : (
            <StepsPanel turns={turns} demo={{ llm, cloud: "mock" }} />
          )}
          {citation && <CitationDrawer citation={citation} onClose={() => setCitation(null)} onOpenDoc={onOpenKb} />}
        </div>
      </section>

      {/* ---------- 問 AI ---------- */}
      {!askOpen && kase && (
        <button className="cp-ask-fab" onClick={() => setAskOpen(true)}>問 AI</button>
      )}
      {askOpen && kase && (
        <AskDrawer
          context={`${kase.case_id} v${viewNo}`}
          sessionId={kase.session_id}
          samples={["為什麼這句算保證獲利？", "有沒有類似的裁罰案例？", "幫我把第 3 條建議改得口語一點"]}
          emptyHint="這件還沒有 AI 初審的 session，先按「AI 初審」。"
          run={async (message, on) => {
            const t = newTurn(message);
            const h = handle(t);
            try {
              await client.chat(kase.session_id, message, (e) => { h(e); on(e); });
            } finally {
              refresh(kase.case_id);
            }
          }}
          onClose={() => setAskOpen(false)}
          onOpenCitation={setCitation}
        />
      )}
    </div>
  );
}

function ProductTable({ kase }: { kase: ReviewCase }) {
  if (!kase.product_check.length) return <p className="muted cp-pad">{kase.status === "pending" ? "按「AI 初審」後顯示。" : "文件沒有提到貨架商品。"}</p>;
  return (
    <table className="cp-table">
      <thead>
        <tr><th>商品</th><th>項目</th><th>文件寫的</th><th>貨架資料</th></tr>
      </thead>
      <tbody>
        {kase.product_check.map((p, i) => (
          <tr key={i} className={p.ok ? "" : "bad"}>
            <td>{p.product_id}</td><td>{p.field}</td><td>{p.doc_value}</td><td>{p.shelf_value}{p.ok ? " ✓" : " ✗"}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

const DECISION_TEXT: Record<string, string> = { pending: "未處理", accept: "採納", edit: "自己改", reject: "不採納" };

/** 意見書預覽（README 15.7.1） */
function OpinionPreview({ kase, findings }: { kase: ReviewCase; findings: CpFinding[] }) {
  const op = kase.opinion;
  const latest = kase.versions[kase.versions.length - 1];
  const basis = [...new Set(findings.flatMap((f) => f.basis))];
  return (
    <div className="cp-opinion">
      <h3>法遵審查意見書</h3>
      <dl className="cp-kv">
        <dt>案號</dt><dd>{kase.case_id}（v{kase.version_no}）</dd>
        <dt>文件</dt><dd>{kase.title}</dd>
        <dt>送審單位</dt><dd>{kase.submitter_dept}・{kase.purpose}</dd>
        <dt>審查人</dt><dd>{op.reviewer || "—"}</dd>
        <dt>核決主管</dt><dd>{op.signed_by || "（待核決）"}</dd>
        <dt>日期</dt><dd>{(op.signed_at || kase.submitted_on).slice(0, 10)}</dd>
      </dl>
      <p className="cp-ai-note">本意見書由 AI 輔助產生，經法令遵循人員審閱</p>
      <h4>一、結論</h4>
      <p>
        <b className={conclusionClass(op.chosen ?? op.suggested)}>{op.chosen_label || (op.chosen ? CONCLUSION[op.chosen] : "（未選）")}</b>
        {op.suggested && <span className="muted">　建議：{op.suggested_label || CONCLUSION[op.suggested]}</span>}
      </p>
      {op.comment && <p>{op.comment}</p>}
      {op.summary && <p className="muted">AI 摘要（參考）：{op.summary}</p>}
      <h4>二、發現事項</h4>
      <table className="cp-table">
        <thead><tr><th>編號</th><th>嚴重度</th><th>頁</th><th>原文</th><th>處理</th></tr></thead>
        <tbody>
          {findings.map((f) => (
            <tr key={f.finding_id}>
              <td>{f.finding_id}</td><td>{f.severity}</td><td>{f.page}</td><td>{f.quote || "（缺漏）"}</td>
              <td>{DECISION_TEXT[f.decision]}{f.reason ? `：${f.reason}` : ""}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <h4>三、必要警語核對</h4>
      <ul className="cp-checks">
        {kase.warnings_check.map((w, i) => <li key={i} className={w.ok ? "ok" : "bad"}><span className="cp-check-icon">{w.ok ? "✓" : "✗"}</span>{w.text}</li>)}
        {!kase.warnings_check.length && <li className="muted">—</li>}
      </ul>
      <h4>四、商品資料核對</h4>
      <ProductTable kase={kase} />
      <h4>五、修訂建議稿（v{latest?.no}）</h4>
      <pre className="cp-pre">{latest?.pages.join("\n\n")}</pre>
      <h4>附錄：引用段落</h4>
      <p className="muted">{basis.join("、") || "—"}</p>
    </div>
  );
}

function NewCaseForm({ client, onDone }: { client: CpClient; onDone: (k: ReviewCase) => void }) {
  const [mode, setMode] = useState<"file" | "text">("file");
  const [file, setFile] = useState<File | null>(null);
  const [text, setText] = useState("");
  const [title, setTitle] = useState("");
  const [dept, setDept] = useState(DEPTS[1]);
  const [purpose, setPurpose] = useState(PURPOSES[0]);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");

  const send = async () => {
    setBusy(true);
    setErr("");
    try {
      const name = title.trim() || file?.name.replace(/\.[^.]+$/, "") || text.trim().slice(0, 16) || "未命名文件";
      let k: ReviewCase;
      if (mode === "file" && file) {
        const info = await client.upload(file);
        k = await client.create({ title: name, submitter_dept: dept, purpose, file_id: info.file_id });
      } else {
        k = await client.create({ title: name, submitter_dept: dept, purpose, text: text.trim() });
      }
      onDone(k);
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="cp-form">
      <div className="cp-seg">
        <button className={mode === "file" ? "on" : ""} onClick={() => setMode("file")}>上傳檔案</button>
        <button className={mode === "text" ? "on" : ""} onClick={() => setMode("text")}>貼文字</button>
      </div>
      {mode === "file" ? (
        <input type="file" accept=".pdf,.png,.jpg,.jpeg" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
      ) : (
        <textarea rows={4} value={text} placeholder="貼上文宣、貼文或話術稿" onChange={(e) => setText(e.target.value)} />
      )}
      <input value={title} placeholder="文件名稱（可留空）" onChange={(e) => setTitle(e.target.value)} />
      <label>送審單位
        <select value={dept} onChange={(e) => setDept(e.target.value)}>{DEPTS.map((d) => <option key={d}>{d}</option>)}</select>
      </label>
      <label>用途
        <select value={purpose} onChange={(e) => setPurpose(e.target.value)}>{PURPOSES.map((p) => <option key={p}>{p}</option>)}</select>
      </label>
      {err && <p className="cp-msg cp-msg-err">{err}</p>}
      <p className="muted">請勿上傳真實個資。</p>
      <button className="cp-btn cp-btn-primary" disabled={busy || (mode === "file" ? !file : !text.trim())} onClick={send}>{busy ? "送出中…" : "送審"}</button>
    </div>
  );
}
