// 客服品質頁（README 第 18 節，F-197）。介面約定：props 不改名；view＝"advisor"／"supervisor"（主管）／"admin"。
// 三欄：今日通話（批次品檢＋摘要）｜逐字稿＋情緒曲線｜評分＋風險＋輔導卡。網址 ?demo=1 → 用 mock.ts（後端沒好也能走完）。
// #/service-qa?call=QA-03 直接打開那一通。
import { useCallback, useEffect, useRef, useState } from "react";
import { ConfirmCard } from "../components/ConfirmCard";
import { href } from "../router";
import type { PendingCard } from "../types";
import { AskAiDrawer } from "./AskAiDrawer";
import { CallList } from "./CallList";
import { CallTranscript, type Focus } from "./CallTranscript";
import { CoachingCard } from "./CoachingCard";
import { mockApi } from "./mock";
import { Findings, RiskCard, ScoreHeader, Scorecard } from "./ScorePanel";
import { realApi } from "./serviceQaApi";
import "./service_qa.css";
import type { CoachingItem, QaBatchSummary, QaCallDetail, QaCallSummary, QaStep, ServiceQaEvent } from "./types";
import { isDemo } from "./util";

const STEP_LABELS: { step: QaStep; label: string }[] = [
  { step: "transcript", label: "讀逐字稿" },
  { step: "scorecard", label: "程式檢核" },
  { step: "sentiment", label: "情緒曲線" },
  { step: "findings", label: "AI 判讀" },
  { step: "score", label: "分數與風險" },
  { step: "coaching", label: "輔導卡" },
];

interface Progress {
  index: number;
  total: number;
  call_id: string;
  steps: Partial<Record<QaStep, "doing" | "done">>;
}

export function ServiceQaPage({ params, view }: { params: Record<string, string>; view: "advisor" | "supervisor" | "admin" }) {
  const [demo, setDemo] = useState(() => isDemo(params));
  useEffect(() => {
    if (isDemo(params)) setDemo(true);
  }, [params]);
  const api = demo ? mockApi : realApi;
  const canAct = view !== "advisor";

  const [calls, setCalls] = useState<QaCallSummary[]>([]);
  const [summary, setSummary] = useState<QaBatchSummary | null>(null);
  const [sessionId, setSessionId] = useState("");
  const [selected, setSelected] = useState(params.call ?? "");
  const [detail, setDetail] = useState<QaCallDetail | null>(null);
  const [running, setRunning] = useState(false);
  const [progress, setProgress] = useState<Progress | null>(null);
  const [busy, setBusy] = useState(false);
  const [pending, setPending] = useState<PendingCard | null>(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [focus, setFocus] = useState<Focus | null>(null);
  const selectedRef = useRef(selected);
  selectedRef.current = selected;

  const loadList = useCallback(async () => {
    try {
      const r = await api.calls();
      setCalls(r.calls);
      setSummary(r.summary);
      if (r.session_id) setSessionId(r.session_id);
      if (!selectedRef.current && r.calls.length) setSelected(r.calls[0].call_id);
      setError("");
    } catch (err) {
      setError(`讀不到通話清單：${(err as Error).message}${demo ? "" : "（後端還沒好時可在網址加 ?demo=1）"}`);
    }
  }, [api, demo]);

  const loadDetail = useCallback(
    async (callId: string) => {
      if (!callId) return;
      try {
        const d = await api.call(callId);
        if (selectedRef.current === callId) setDetail(d);
        if (d.session_id) setSessionId((s) => s || d.session_id);
      } catch (err) {
        setError(`讀不到通話 ${callId}：${(err as Error).message}`);
      }
    },
    [api],
  );

  useEffect(() => {
    loadList();
  }, [loadList]);

  // 網址指定的通話（首頁需回電清單點進來）
  useEffect(() => {
    if (params.call && params.call !== selectedRef.current) setSelected(params.call);
  }, [params.call]);

  useEffect(() => {
    setDetail((d) => (d && d.call_id === selected ? d : null));
    setPending(null);
    loadDetail(selected);
  }, [selected, loadDetail]);

  useEffect(() => {
    if (!notice) return;
    const t = window.setTimeout(() => setNotice(""), 6000);
    return () => window.clearTimeout(t);
  }, [notice]);

  const select = (callId: string) => {
    setSelected(callId);
    window.history.replaceState(null, "", href("service_qa", { call: callId, ...(params.demo === "1" ? { demo: "1" } : {}) }));
  };

  const jump = (t: number) => setFocus({ time: t, nonce: Date.now() });

  const runBatch = async () => {
    setRunning(true);
    setError("");
    setProgress(null);
    try {
      await api.runBatch((e: ServiceQaEvent) => {
        if (e.type === "qa_progress")
          setProgress((p) => {
            const same = p && p.call_id === e.call_id;
            const steps = { ...(same ? p.steps : {}), [e.step]: e.done ? "done" : "doing" } as Progress["steps"];
            return { index: e.index, total: e.total, call_id: e.call_id, steps };
          });
        if (e.type === "call_scored") {
          setCalls((prev) => prev.map((c) => (c.call_id === e.call.call_id ? e.call : c)));
          if (e.summary) setSummary(e.summary);
          if (e.call.call_id === selectedRef.current) loadDetail(e.call.call_id);
        }
        if (e.type === "message") setNotice(e.text);
        if (e.type === "error") setError(e.message);
      });
    } catch (err) {
      setError(`批次品檢失敗：${(err as Error).message}`);
    } finally {
      setRunning(false);
      setProgress(null);
      await loadList();
      loadDetail(selectedRef.current);
    }
  };

  const saveCoaching = async (items: CoachingItem[]) => {
    if (!detail) return false;
    setBusy(true);
    try {
      setDetail(await api.patchCoaching(detail.call_id, { items }));
      setNotice("輔導卡已儲存");
      return true;
    } catch (err) {
      setError(`儲存失敗：${(err as Error).message}`);
      return false;
    } finally {
      setBusy(false);
    }
  };

  const onActionEvent = (e: ServiceQaEvent) => {
    if (e.type === "confirmation_required") setPending({ action_id: e.action_id, ...e.card });
    if (e.type === "coaching_sent") setNotice(`${e.call_id} 輔導卡已送出`);
    if (e.type === "message") setNotice(e.text);
    if (e.type === "error") setError(e.message);
  };

  const sendCoaching = async () => {
    if (!detail) return;
    setBusy(true);
    setError("");
    try {
      await api.sendCoaching(detail.call_id, onActionEvent);
    } catch (err) {
      setError(`送輔導失敗：${(err as Error).message}`);
    } finally {
      setBusy(false);
    }
  };

  const decide = async (approve: boolean) => {
    if (!pending || !detail) return;
    const card = pending;
    setPending(null);
    setBusy(true);
    try {
      await api.decide(card.action_id, detail.session_id || sessionId, approve, onActionEvent);
    } catch (err) {
      setError(`確認失敗：${(err as Error).message}`);
    } finally {
      setBusy(false);
      loadDetail(detail.call_id);
      loadList();
    }
  };

  const escalate = async () => {
    if (!detail) return;
    setBusy(true);
    setError("");
    try {
      const r = await api.escalate(detail.call_id);
      if (r.call) setDetail(r.call);
      else loadDetail(detail.call_id);
      setNotice(`已轉法遵：案件 ${r.case_id}（逐字稿片段已送流程 C）`);
      loadList();
    } catch (err) {
      setError(`轉法遵失敗：${(err as Error).message}`);
    } finally {
      setBusy(false);
    }
  };

  const shown = detail && detail.call_id === selected ? detail : null;

  return (
    <div className="sq-page">
      {(demo || error || notice) && (
        <div className="sq-banner">
          {demo && <span className="sq-tag">示範資料（?demo=1）</span>}
          {notice && <span className="sq-notice">{notice}</span>}
          {error && (
            <span className="sq-error">
              {error}
              <button className="sq-ask-close" onClick={() => setError("")} aria-label="關閉">
                ×
              </button>
            </span>
          )}
        </div>
      )}
      <div className="sq-grid">
        <CallList calls={calls} summary={summary} selected={selected} running={running} canAct={canAct} onRun={runBatch} onSelect={select} />

        {shown ? (
          <CallTranscript call={shown} focus={focus} onJump={jump} />
        ) : (
          <section className="sq-col sq-mid sq-empty">{selected ? "載入中…" : "左邊選一通通話。"}</section>
        )}

        <aside className="sq-col sq-right">
          {running && progress && (
            <section className="sq-card sq-progress">
              <h4>
                批次品檢 第 {progress.index}／{progress.total} 通 <small>{progress.call_id}</small>
              </h4>
              <ul>
                {STEP_LABELS.map((s) => (
                  <li key={s.step} className={`sq-step sq-step-${progress.steps[s.step] ?? "todo"}`}>
                    <span>{progress.steps[s.step] === "done" ? "✓" : progress.steps[s.step] === "doing" ? "…" : "○"}</span>
                    {s.label}
                  </li>
                ))}
              </ul>
              <div className="sq-bar">
                <i style={{ width: `${Math.round(((progress.index - 1) / progress.total) * 100)}%` }} />
              </div>
            </section>
          )}
          {shown && shown.status === "scored" ? (
            <>
              <ScoreHeader call={shown} />
              <Scorecard call={shown} onJump={jump} />
              <RiskCard call={shown} />
              <Findings call={shown} onJump={jump} />
              <CoachingCard call={shown} busy={busy || running} canAct={canAct} onJump={jump} onSave={saveCoaching} onSend={sendCoaching} onEscalate={escalate} />
            </>
          ) : (
            !running && (
              <div className="sq-empty sq-howto">
                <b>還沒品檢</b>
                <ol>
                  <li>按左上「批次品檢」</li>
                  <li>點一通看逐字稿與扣分</li>
                  <li>改輔導卡 →「送輔導」；不當推銷 →「轉法遵」</li>
                </ol>
                {!canAct && <p className="muted">目前是唯讀身分，只有客服主管能執行。</p>}
              </div>
            )
          )}
          {pending && (
            <div className="sq-confirm">
              <ConfirmCard card={pending} busy={busy} onDecide={(ok) => decide(ok)} />
            </div>
          )}
        </aside>
      </div>
      <AskAiDrawer api={api} sessionId={sessionId} callId={selected} />
    </div>
  );
}
