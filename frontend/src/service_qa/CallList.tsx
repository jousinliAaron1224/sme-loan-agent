// 左欄：批次品檢按鈕、摘要（平均、需回電、各項通過率、常見問題前三名）、今日通話清單（分數＋風險燈）。
import type { QaBatchSummary, QaCallSummary } from "./types";
import { mmss, RISK_CLASS } from "./util";

interface Props {
  calls: QaCallSummary[];
  summary: QaBatchSummary | null;
  selected: string;
  running: boolean;
  canAct: boolean;
  onRun: () => void;
  onSelect: (callId: string) => void;
}

export function CallList({ calls, summary, selected, running, canAct, onRun, onSelect }: Props) {
  const scored = summary?.scored ?? 0;
  return (
    <aside className="sq-col sq-left">
      <div className="sq-col-head">
        <h3>今日通話</h3>
        <button className="sq-btn sq-btn-primary" disabled={running || !canAct} onClick={onRun} title={canAct ? "" : "客服主管才能執行"}>
          {running ? "品檢中…" : scored ? "重新品檢" : "批次品檢"}
        </button>
      </div>

      {summary && scored > 0 && (
        <section className="sq-summary">
          <div className="sq-kpis">
            <div>
              <small>平均</small>
              <b>{summary.avg_score ?? "—"}</b>
            </div>
            <div className={summary.callbacks.length ? "sq-kpi-alert" : ""}>
              <small>需回電</small>
              <b>{summary.callbacks.length}</b>
            </div>
            <div>
              <small>已品檢</small>
              <b>
                {summary.scored}／{summary.total}
              </b>
            </div>
          </div>
          <ul className="sq-rates">
            {summary.pass_rates.map((r) => {
              const pct = r.total ? Math.round((r.passed / r.total) * 100) : 0;
              return (
                <li key={r.rule_id} title={`${r.rule_id} ${r.label}：${r.passed}／${r.total} 通過`}>
                  <span className="sq-rate-label">{r.label}</span>
                  <span className="sq-bar">
                    <i style={{ width: `${pct}%` }} className={pct < 80 ? "sq-bar-low" : ""} />
                  </span>
                  <span className="sq-rate-pct">{pct}%</span>
                </li>
              );
            })}
          </ul>
          {summary.top_issues.length > 0 && (
            <p className="sq-top">
              常見問題：
              {summary.top_issues.map((t, i) => (
                <span key={t.rule_id}>
                  {i > 0 && "、"}
                  {t.label}×{t.count}
                </span>
              ))}
            </p>
          )}
          {summary.callbacks.length > 0 && (
            <div className="sq-callbacks">
              <b>需回電</b>
              {summary.callbacks.map((c) => (
                <button key={c.call_id} className="sq-callback" onClick={() => onSelect(c.call_id)}>
                  {c.call_id} {c.topic}・{c.agent_name}
                  <small>{c.reasons[0]}</small>
                </button>
              ))}
            </div>
          )}
        </section>
      )}

      <ul className="sq-calls">
        {calls.map((c) => (
          <li key={c.call_id}>
            <button className={`sq-call${c.call_id === selected ? " active" : ""}`} onClick={() => onSelect(c.call_id)}>
              <span className="sq-call-main">
                <b>{c.call_id}</b> {c.topic}
                <small>
                  {c.agent_id} {c.agent_name}・{mmss(c.duration)}
                </small>
              </span>
              <span className="sq-call-side">
                {c.status === "scored" ? (
                  <>
                    <b className="sq-call-score">{c.score}</b>
                    {c.risk && <span className={`sq-risk ${RISK_CLASS[c.risk]}`}>{c.risk}</span>}
                  </>
                ) : (
                  <small className="muted">未品檢</small>
                )}
              </span>
              {(c.coaching_status === "sent" || c.escalation) && (
                <span className="sq-call-tags">
                  {c.coaching_status === "sent" && <span className="sq-tag sq-tag-ok">已送輔導</span>}
                  {c.escalation && <span className="sq-tag">已轉法遵</span>}
                </span>
              )}
            </button>
          </li>
        ))}
      </ul>
    </aside>
  );
}
