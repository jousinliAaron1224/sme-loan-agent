// 輔導卡：問題、原句與時間、建議說法、範例句；主管可以直接改（PATCH）；「送輔導」走確認卡；有不當推銷可「轉法遵」。
import { useEffect, useState } from "react";
import type { CoachingItem, QaCallDetail } from "./types";
import { maskPii, mmss } from "./util";

interface Props {
  call: QaCallDetail;
  busy: boolean;
  canAct: boolean;
  onJump: (t: number) => void;
  onSave: (items: CoachingItem[]) => Promise<boolean>;
  onSend: () => void;
  onEscalate: () => void;
}

export function CoachingCard({ call, busy, canAct, onJump, onSave, onSend, onEscalate }: Props) {
  const c = call.coaching;
  const [editing, setEditing] = useState(false);
  const [items, setItems] = useState<CoachingItem[]>(c.items);
  useEffect(() => {
    if (!editing) setItems(c.items);
  }, [c.items, editing]);
  useEffect(() => {
    setEditing(false);
  }, [call.call_id]);

  const sent = c.status === "sent";
  const canEscalate = call.has_misselling || call.failed_rules.includes("R-QA05");
  const set = (i: number, k: keyof CoachingItem, v: string) => setItems((prev) => prev.map((it, j) => (j === i ? { ...it, [k]: v } : it)));

  const save = async () => {
    if (await onSave(items)) setEditing(false);
  };

  return (
    <section className="sq-card sq-coaching">
      <h4>
        輔導卡
        <span className={`sq-tag ${sent ? "sq-tag-ok" : ""}`}>{sent ? "已送出" : c.items.length ? (c.edited_by_human ? "草稿（已修改）" : "草稿") : "無"}</span>
      </h4>
      {!c.items.length && <p className="muted">{call.status === "scored" ? "這通沒有扣分，不用輔導。" : "品檢後會自動寫輔導卡草稿。"}</p>}
      {(editing ? items : c.items).map((it, i) => (
        <div key={it.item_id} className="sq-coach-item">
          <div className="sq-coach-problem">
            {it.rule_id && <small>{it.rule_id}</small>}
            {editing ? <input value={it.problem} onChange={(e) => set(i, "problem", e.target.value)} aria-label="問題" /> : <b>{it.problem}</b>}
          </div>
          {it.quote && (
            <div className="sq-coach-quote">
              {it.time !== null && (
                <button className="sq-time" onClick={() => onJump(it.time!)}>
                  {mmss(it.time)}
                </button>
              )}
              <q>{maskPii(it.quote)}</q>
            </div>
          )}
          <dl>
            <dt>建議</dt>
            <dd>{editing ? <textarea rows={2} value={it.suggestion} onChange={(e) => set(i, "suggestion", e.target.value)} aria-label="建議說法" /> : it.suggestion}</dd>
            <dt>範例句</dt>
            <dd className="sq-example">
              {editing ? <textarea rows={2} value={it.example} onChange={(e) => set(i, "example", e.target.value)} aria-label="範例句" /> : `「${it.example}」`}
            </dd>
          </dl>
        </div>
      ))}
      {sent && <p className="muted">已於 {c.sent_at} 由 {c.sent_by} 送出。</p>}
      {call.escalation && (
        <p className="sq-escalated">
          已轉法遵：案件 <b>{call.escalation.case_id}</b>（{call.escalation.escalated_at}）
        </p>
      )}
      <div className="sq-actions">
        {editing ? (
          <>
            <button className="sq-btn" disabled={busy} onClick={() => setEditing(false)}>
              取消
            </button>
            <button className="sq-btn sq-btn-primary" disabled={busy} onClick={save}>
              儲存
            </button>
          </>
        ) : (
          <>
            {c.items.length > 0 && !sent && (
              <button className="sq-btn" disabled={busy || !canAct} onClick={() => setEditing(true)}>
                修改
              </button>
            )}
            {c.items.length > 0 && !sent && (
              <button className="sq-btn sq-btn-primary" disabled={busy || !canAct} onClick={onSend}>
                送輔導
              </button>
            )}
            {canEscalate && !call.escalation && (
              <button className="sq-btn sq-btn-warn" disabled={busy || !canAct} onClick={onEscalate}>
                轉法遵
              </button>
            )}
          </>
        )}
      </div>
    </section>
  );
}
