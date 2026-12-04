// 中欄：通話標題、情緒曲線（只標客戶，負面標紅）、逐字稿（違規片段紅底、AI 發現橘底；點時間跳到那句並閃一下）。
// 逐字稿畫法參考 components/MeetingPanel.tsx（不改它，這裡另寫一份）。
// 第五份 F-348／F-349：段落標籤用中文規則名（不顯示 R-QA 代碼）；名稱與文字經 displayText；情緒來源不標「示範」。
import { useEffect, useRef } from "react";
import { displayName, displayText } from "../lib/displayText";
import type { QaCallDetail, QaSegment, QaSentiment } from "./types";
import { maskPii, mmss } from "./util";

export interface Focus {
  time: number;
  nonce: number;
}

/** 某一段落在 [start, end) 裡就算這段 */
const segAt = (segs: QaSegment[], t: number) => segs.find((s) => t >= s.start && t < s.end) ?? segs.find((s) => Math.floor(s.start) === Math.floor(t));

export function CallTranscript({ call, focus, onJump }: { call: QaCallDetail; focus: Focus | null; onJump: (t: number) => void }) {
  const box = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!focus || !box.current) return;
    const seg = segAt(call.segments, focus.time);
    if (!seg) return;
    const el = box.current.querySelector<HTMLElement>(`[data-seg="${seg.seg_id}"]`);
    if (!el) return;
    el.scrollIntoView({ behavior: "smooth", block: "center" });
    el.classList.remove("sq-flash");
    void el.offsetWidth; // 重新觸發動畫
    el.classList.add("sq-flash");
  }, [focus, call.segments]);

  // 每段的標記：違規（程式規則沒過）＞AI 發現
  const marks = new Map<number, { kind: "violation" | "finding"; tags: string[] }>();
  const mark = (t: number | null, kind: "violation" | "finding", tag: string) => {
    if (t === null) return;
    const seg = segAt(call.segments, t);
    if (!seg) return;
    const m = marks.get(seg.seg_id) ?? { kind, tags: [] };
    if (kind === "violation") m.kind = "violation";
    if (!m.tags.includes(tag)) m.tags.push(tag);
    marks.set(seg.seg_id, m);
  };
  call.rules.filter((r) => !r.passed).forEach((r) => mark(r.time, "violation", r.label || "扣分"));
  call.findings.forEach((f) => mark(f.time, "finding", f.category_label || "AI 發現"));
  const negative = new Set((call.sentiment?.points ?? []).filter((p) => p.label === "NEGATIVE").map((p) => p.seg_id));

  return (
    <section className="sq-col sq-mid">
      <div className="sq-col-head">
        <h3>
          {call.call_id} {displayText(call.topic)}
          <small>
            {displayName(call.agent_name)}・{mmss(call.duration)}・{call.started_at}
          </small>
        </h3>
      </div>
      {call.sentiment ? (
        <SentimentCurve sentiment={call.sentiment} duration={call.duration} onJump={onJump} />
      ) : (
        null
      )}
      <div className="sq-transcript" ref={box}>
        {call.segments.map((s) => {
          const m = marks.get(s.seg_id);
          const cls = ["sq-seg", s.role === "客戶" ? "sq-seg-client" : "", m ? `sq-seg-${m.kind}` : "", negative.has(s.seg_id) ? "sq-seg-neg" : ""].filter(Boolean).join(" ");
          return (
            <div key={s.seg_id} data-seg={s.seg_id} className={cls}>
              <button className="sq-time" onClick={() => onJump(s.start)}>
                {mmss(s.start)}
              </button>
              <b className="sq-who">{s.role}</b>
              <span className="sq-text">{displayText(maskPii(s.text))}</span>
              {m && (
                <span className="sq-seg-tags">
                  {m.tags.map((t) => (
                    <span key={t} className={`sq-tag ${m.kind === "violation" ? "sq-tag-bad" : "sq-tag-warn"}`}>
                      {t}
                    </span>
                  ))}
                </span>
              )}
            </div>
          );
        })}
      </div>
    </section>
  );
}

/** 情緒曲線：x＝時間、y＝客戶負面分數；負面點標紅，點了跳到那句 */
function SentimentCurve({ sentiment, duration, onJump }: { sentiment: QaSentiment; duration: number; onJump: (t: number) => void }) {
  const W = 600;
  const H = 64;
  const pad = 6;
  const pts = sentiment.points;
  const x = (t: number) => pad + (t / Math.max(duration, 1)) * (W - pad * 2);
  const y = (v: number) => H - pad - v * (H - pad * 2);
  const path = pts.map((p, i) => `${i ? "L" : "M"}${x(p.start).toFixed(1)},${y(p.negative).toFixed(1)}`).join(" ");
  const negCount = pts.filter((p) => p.label === "NEGATIVE").length;
  return (
    <div className="sq-curve">
      <div className="sq-curve-label">
        客戶情緒
        {negCount > 0 && <span className="sq-curve-neg">負面 {negCount} 段</span>}
      </div>
      <svg viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" role="img" aria-label={`客戶負面情緒曲線，負面 ${negCount} 段`}>
        <line x1={pad} x2={W - pad} y1={y(0.5)} y2={y(0.5)} className="sq-curve-mid" />
        {pts.length > 1 && <path d={path} className="sq-curve-line" vectorEffect="non-scaling-stroke" />}
        {pts.map((p) => (
          <circle
            key={p.seg_id}
            cx={x(p.start)}
            cy={y(p.negative)}
            r={p.label === "NEGATIVE" ? 5 : 3}
            className={p.label === "NEGATIVE" ? "sq-dot-neg" : "sq-dot"}
            onClick={() => onJump(p.start)}
          >
            <title>
              {mmss(p.start)} {p.label === "NEGATIVE" ? "負面" : p.label === "POSITIVE" ? "正面" : p.label === "MIXED" ? "混合" : "中性"}
            </title>
          </circle>
        ))}
      </svg>
      <div className="sq-curve-axis">
        <span>00:00</span>
        <span>{mmss(duration)}</span>
      </div>
    </div>
  );
}
