// 右欄：分數＋風險、評分表（點時間 → 逐字稿跳到那句）、AI 判讀（不計分）、客訴風險卡。輔導卡在 CoachingCard。
import type { QaCallDetail } from "./types";
import { maskPii, mmss, RISK_CLASS } from "./util";

export function ScoreHeader({ call }: { call: QaCallDetail }) {
  return (
    <div className="sq-score-head">
      <div>
        <small>評分</small>
        <b className={`sq-big${(call.score ?? 100) < 70 ? " sq-big-bad" : ""}`}>{call.score ?? "—"}</b>
      </div>
      <div>
        <small>客訴風險</small>
        {call.risk ? <span className={`sq-risk sq-risk-lg ${RISK_CLASS[call.risk]}`}>{call.risk}</span> : <b className="sq-big">—</b>}
      </div>
    </div>
  );
}

export function Scorecard({ call, onJump }: { call: QaCallDetail; onJump: (t: number) => void }) {
  return (
    <section className="sq-card">
      <h4>評分表 <small className="muted">分數由程式依評分表計算</small></h4>
      <ul className="sq-rules">
        {call.rules.map((r) => (
          <li key={r.rule_id} className={r.passed ? "sq-rule-ok" : r.major ? "sq-rule-major" : "sq-rule-bad"}>
            <span className="sq-rule-mark">{r.passed ? "✓" : "✗"}</span>
            <span className="sq-rule-name">
              <small>{r.rule_id}</small> {r.label}
              {r.major && <span className="sq-tag sq-tag-bad">重大缺失</span>}
              {!r.passed && r.message && <em>{r.message}</em>}
            </span>
            {r.time !== null ? (
              <button className="sq-time" onClick={() => onJump(r.time!)} title={maskPii(r.quote)}>
                {mmss(r.time)}
              </button>
            ) : (
              <span />
            )}
            <span className="sq-rule-score">
              {r.score}/{r.weight}
            </span>
          </li>
        ))}
      </ul>
    </section>
  );
}

export function Findings({ call, onJump }: { call: QaCallDetail; onJump: (t: number) => void }) {
  if (!call.findings.length && !call.unverified.length) return null;
  return (
    <section className="sq-card">
      <h4>AI 判讀 <small className="muted">不計分，附原句</small></h4>
      <ul className="sq-findings">
        {call.findings.map((f) => (
          <li key={f.finding_id}>
            <span className="sq-tag sq-tag-warn">{f.category}</span>
            <button className="sq-time" onClick={() => onJump(f.time)}>
              {mmss(f.time)}
            </button>
            {f.message}
            <q>{maskPii(f.quote)}</q>
          </li>
        ))}
      </ul>
      {call.unverified.length > 0 && (
        <details className="sq-unverified">
          <summary>未驗證 {call.unverified.length} 筆（原句或時間對不上，不採用）</summary>
          {call.unverified.map((u, i) => (
            <p key={i}>
              <q>{maskPii(u.quote)}</q> {u.message} <span className="muted">（{u.error}）</span>
            </p>
          ))}
        </details>
      )}
    </section>
  );
}

export function RiskCard({ call }: { call: QaCallDetail }) {
  const r = call.risk_detail;
  if (!r) return null;
  return (
    <section className={`sq-card sq-risk-card ${RISK_CLASS[r.level]}-card`}>
      <h4>
        客訴風險 <span className={`sq-risk ${RISK_CLASS[r.level]}`}>{r.level}</span>
        {call.needs_callback && <span className="sq-tag sq-tag-bad">需回電</span>}
      </h4>
      {r.reasons.length ? (
        <ul className="sq-reasons">
          {r.reasons.map((x) => (
            <li key={x}>{x}</li>
          ))}
        </ul>
      ) : (
        <p className="muted">沒有負面段落、關鍵詞或未解決。</p>
      )}
      {call.needs_callback && <p className="muted">已列入今天的需回電清單；系統不會自動聯絡客戶。</p>}
    </section>
  );
}
