// 留言單（F-268，變更文件 6.4）：稱呼、聯絡方式（電話或 Email 二擇一）、方便時段、需求摘要（可改）。
// 兩步：填寫 → 確認卡 →「確認送出」才呼叫 POST /api/public/guide/handoffs（confirmed: true）。不收身分證字號、帳號、密碼。
import { useState } from "react";
import { displayText } from "../lib/displayText";
import { createHandoff } from "./api";
import { TIME_SLOTS, type HandoffRequest, type TimeSlot } from "./types";

const PHONE = /^[0-9-]+$/;
const EMAIL = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

function check(name: string, method: "phone" | "email", contact: string, summary: string): string | null {
  const n = name.trim();
  if (n.length < 1 || n.length > 20) return "稱呼請填 1～20 字";
  const c = contact.trim();
  if (method === "phone") {
    const digits = c.replace(/-/g, "").length;
    if (!PHONE.test(c) || digits < 8 || digits > 15) return "電話請填 8～15 位數字（可含 -）";
  } else if (!EMAIL.test(c)) return "Email 格式不對";
  const s = summary.trim();
  if (s.length < 1 || s.length > 300) return "想處理的事請填 1～300 字";
  return null;
}

export function HandoffForm({
  conversationId,
  summary: initial,
  onCancel,
  onDone,
}: {
  conversationId: string;
  summary: string;
  onCancel: () => void;
  onDone: (id: string) => void;
}) {
  const [name, setName] = useState("");
  const [method, setMethod] = useState<"phone" | "email">("phone");
  const [contact, setContact] = useState("");
  const [slots, setSlots] = useState<TimeSlot[]>([]);
  const [summary, setSummary] = useState(initial.slice(0, 300));
  const [step, setStep] = useState<"fill" | "confirm">("fill");
  const [err, setErr] = useState<string | null>(null);
  const [sending, setSending] = useState(false);

  const toggle = (s: TimeSlot) => setSlots((xs) => (xs.includes(s) ? xs.filter((x) => x !== s) : [...xs, s]));

  const next = () => {
    const e = check(name, method, contact, summary);
    setErr(e);
    if (!e) setStep("confirm");
  };

  const submit = async () => {
    setSending(true);
    setErr(null);
    const body: HandoffRequest = {
      conversation_id: conversationId,
      name: name.trim(),
      contact_method: method,
      contact: contact.trim(),
      time_slots: slots,
      summary: summary.trim(),
      confirmed: true,
    };
    try {
      const r = await createHandoff(body);
      onDone(r.id);
    } catch (e) {
      setErr((e as Error).message);
      setSending(false);
    }
  };

  return (
    <div className="guide-scrim" onClick={onCancel}>
      <div className="guide-modal" role="dialog" aria-modal="true" aria-label="留言給行員" onClick={(e) => e.stopPropagation()}>
        <h3>{step === "fill" ? "留言給行員" : "確認留言內容"}</h3>
        {step === "fill" ? (
          <div className="guide-form">
            <label className="guide-field">
              <span>怎麼稱呼您</span>
              <input value={name} maxLength={20} onChange={(e) => setName(e.target.value)} placeholder="王先生" />
            </label>
            <div className="guide-field">
              <span>聯絡方式</span>
              <div className="guide-contact">
                <div className="guide-seg" role="radiogroup" aria-label="聯絡方式">
                  {(["phone", "email"] as const).map((m) => (
                    <button
                      key={m}
                      type="button"
                      role="radio"
                      aria-checked={method === m}
                      className={method === m ? "on" : ""}
                      onClick={() => setMethod(m)}
                    >
                      {m === "phone" ? "電話" : "Email"}
                    </button>
                  ))}
                </div>
                <input
                  value={contact}
                  inputMode={method === "phone" ? "tel" : "email"}
                  onChange={(e) => setContact(e.target.value)}
                  placeholder={method === "phone" ? "09xx-xxx-xxx" : "name@example.com"}
                  aria-label={method === "phone" ? "電話" : "Email"}
                />
              </div>
            </div>
            <div className="guide-field">
              <span>方便的時段</span>
              <div className="guide-chips">
                {TIME_SLOTS.map((s) => (
                  <button key={s} type="button" className={slots.includes(s) ? "guide-chip on" : "guide-chip"} onClick={() => toggle(s)}>
                    {s}
                  </button>
                ))}
              </div>
            </div>
            <label className="guide-field">
              <span>想處理的事</span>
              <textarea value={summary} maxLength={300} rows={3} onChange={(e) => setSummary(e.target.value)} placeholder="AI 小幫手幫您整理的摘要（可改）" />
            </label>
          </div>
        ) : (
          <dl className="guide-confirm">
            <dt>稱呼</dt>
            <dd>{name.trim()}</dd>
            <dt>{method === "phone" ? "電話" : "Email"}</dt>
            <dd>{contact.trim()}</dd>
            <dt>方便的時段</dt>
            <dd>{slots.length ? slots.join("、") : "都可以"}</dd>
            <dt>想處理的事</dt>
            <dd>{summary.trim()}</dd>
          </dl>
        )}
        {err && <p className="guide-err">{displayText(err)}</p>}
        <div className="guide-row end">
          {step === "fill" ? (
            <>
              <button className="guide-btn ghost" onClick={onCancel}>
                取消
              </button>
              <button className="guide-btn" onClick={next}>
                下一步
              </button>
            </>
          ) : (
            <>
              <button className="guide-btn ghost" disabled={sending} onClick={() => setStep("fill")}>
                返回修改
              </button>
              <button className="guide-btn" disabled={sending} onClick={submit}>
                {sending ? "送出中…" : "確認送出"}
              </button>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
