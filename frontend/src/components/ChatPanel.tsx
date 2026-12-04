import { useEffect, useRef, useState } from "react";
import type { ChatItem, Citation, EditableRow, PendingCard } from "../types";
import { CitedText } from "./CitedText";
import { ConfirmCard } from "./ConfirmCard";

// 左側對話區（F-05）

const SAMPLES = ["我的帳戶還有多少錢？", "幫我分析最近三個月的支出", "最近有哪些交易？", "幫我轉 5000 給媽媽"];
const BUSINESS_SAMPLES = ["公司帳戶還有多少錢？", "幫我分析最近三個月的支出", "最近有哪些交易？", "幫我轉 20000 給主要供應商"];

interface Props {
  items: ChatItem[];
  pending: PendingCard[];
  busy: boolean;
  isBusiness: boolean;
  onSend: (text: string) => void;
  onDecide: (actionId: string, approve: boolean, edits?: { rows: EditableRow[] }) => void;
  onOpenCitation: (c: Citation) => void;
  samples?: string[];
  placeholder?: string;
  onUpload?: (file: File) => void;
}

export function ChatPanel({ items, pending, busy, isBusiness, onSend, onDecide, onOpenCitation, samples, placeholder, onUpload }: Props) {
  const [text, setText] = useState("");
  const bottom = useRef<HTMLDivElement>(null);
  useEffect(() => {
    bottom.current?.scrollIntoView({ behavior: "smooth" });
  }, [items, pending, busy]);

  const send = (value: string) => {
    if (!value.trim() || busy) return;
    onSend(value.trim());
    setText("");
  };

  return (
    <main className="chat">
      <div className="messages">
        {items.length === 0 && <p className="muted">直接用中文告訴 Agent 你想辦什麼事，或點下面的範例。</p>}
        {items.map((m) => (
          <div key={m.id} className={`bubble bubble-${m.role}`}>
            {m.role === "assistant" ? <CitedText text={m.text} citations={m.citations ?? []} onOpen={onOpenCitation} /> : m.text}
          </div>
        ))}
        {pending.map((card) => (
          <ConfirmCard key={card.action_id} card={card} busy={busy} onDecide={(ok, edits) => onDecide(card.action_id, ok, edits)} />
        ))}
        {busy && <div className="typing">Agent 處理中…</div>}
        <div ref={bottom} />
      </div>
      <div className="samples">
        {(samples ?? (isBusiness ? BUSINESS_SAMPLES : SAMPLES)).map((s) => (
          <button key={s} disabled={busy} onClick={() => send(s)}>
            {s}
          </button>
        ))}
      </div>
      <form
        className="composer"
        onSubmit={(e) => {
          e.preventDefault();
          send(text);
        }}
      >
        {onUpload && (
          <label className={`attach${busy ? " disabled" : ""}`} title="上傳面談錄音（mp3／m4a／wav）或對帳單（png／jpg／pdf）。請勿上傳真實個資">
            📎
            <input type="file" accept=".mp3,.m4a,.wav,.png,.jpg,.jpeg,.pdf" disabled={busy} hidden
              onChange={(e) => { const f = e.target.files?.[0]; if (f) onUpload(f); e.target.value = ""; }} />
          </label>
        )}
        <input value={text} onChange={(e) => setText(e.target.value)} placeholder={placeholder ?? "輸入你想辦的事…"} disabled={busy} />
        <button type="submit" disabled={busy || !text.trim()}>
          送出
        </button>
      </form>
    </main>
  );
}
