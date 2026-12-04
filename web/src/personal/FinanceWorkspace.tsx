import { useRef, useState, type ReactNode } from "react";
import { ChatLog, Composer } from "../business/ui";
import type { Msg } from "../business/types";
import "../business/business.css";
import "./personal.css";

const noSteps = new Set<string>();

function message(id: number, who: Msg["who"], text: string): Msg {
  return { id, who, text, options: [], at: "", facts: {}, step: "" };
}

type Option = { label: string } & ({ prompt: string } | { target: string });

export function FinanceWorkspace({ children, greeting, options, optionTitle, disabled, actions, onMessage }: {
  children: ReactNode;
  greeting: string;
  options: Option[];
  optionTitle: string;
  disabled: boolean;
  actions?: ReactNode;
  onMessage: (text: string) => Promise<string>;
}) {
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [messages, setMessages] = useState(() => [message(0, "agent", greeting)]);
  const nextId = useRef(1);

  function append(who: Msg["who"], text: string) {
    const item = message(nextId.current++, who, text);
    setMessages((previous) => [...previous, item]);
  }

  async function send(text: string) {
    if (busy || disabled) return;
    setBusy(true);
    append("owner", text);
    try {
      append("agent", await onMessage(text));
    } catch (error) {
      append("agent", error instanceof Error ? error.message : "目前無法回覆，請再試一次。");
    } finally {
      setBusy(false);
    }
  }

  function pick(option: Option) {
    if ("prompt" in option) {
      setOpen(true);
      void send(option.prompt);
    } else {
      const target = document.getElementById(option.target);
      target?.scrollIntoView({ block: "start" });
      target?.focus({ preventScroll: true });
    }
  }

  return (
    <div className="pf-workspace">
      <button type="button" className="pf-primary pf-chat-toggle" aria-expanded={open}
        aria-controls="finance-chat" onClick={() => setOpen(!open)}>
        {open ? "收合對話" : "開啟對話"}
      </button>
      <aside id="finance-chat" aria-label="收支助理" className={`business-root pf-chat${open ? " pf-chat-open" : ""}`}>
        <div className="pane chat">
          <h2 className="pf-chat-heading">收支助理</h2>
          <ChatLog list={messages} busy={busy} editable={noSteps} edit={() => {}} pick={send} />
          <Composer placeholder="輸入您的問題" autoFocus={false} busy={busy || disabled} onSend={send} />
        </div>
      </aside>
      <div className="pf-work-panel">
        <section className="pf-card pf-work-options" aria-labelledby="pf-work-options">
          <h2 id="pf-work-options">{optionTitle}</h2>
          <div className="pf-inline">
            {options.map((option) => <button key={option.label} type="button" className="pf-secondary"
              disabled={busy || disabled} onClick={() => pick(option)}>{option.label}</button>)}
            {!busy && actions}
          </div>
        </section>
        <div className="pf-work-content">{children}</div>
      </div>
    </div>
  );
}
