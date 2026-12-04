// 複製自 web/src/business/ui.tsx 的對話欄（log／msg／opts／composer），改了什麼：
// 只留文字＋選項按鈕（README 23.2.2）：選項按了送 select {option}，選過的變灰、旁邊「修改」回到那一步（goto）；
// 打字送 chat（不推進步驟）；拿掉出處數字、上傳；class 加 g- 前綴。
// 第五份 F-349：訊息與選項文字顯示時經過 lib/displayText（送出的選項值用原文）。
import { useEffect, useRef, useState } from "react";
import { displayText } from "../lib/displayText";
import type { ChatMsg, Send } from "./types";

export function ChatColumn({ chat, send, onAsk, busy, currentStep }: {
  chat: ChatMsg[];
  send: Send;
  onAsk: (text: string) => void;
  busy: boolean;
  currentStep: string;
}) {
  const [text, setText] = useState("");
  const end = useRef<HTMLDivElement>(null);
  // F-324：一定要用大括號。新版 Chrome 的 scrollIntoView 會回傳 Promise，箭頭函式直接回傳它會被 React 當成清除函式，
  // 卸載時（切換檢視身分、登出）呼叫 Promise 丟出「is not a function」，整個 App 變白畫面。
  useEffect(() => {
    end.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [chat.length, busy]);
  const lastAgent = [...chat].reverse().find((m) => m.who === "agent")?.id;
  return (
    <section className="g-chat">
      <div className="g-log">
        {chat.map((m) => {
          const live = m.id === lastAgent && m.step_id === currentStep;
          return (
            <div key={m.id} className={`g-msg${m.who === "staff" ? " me" : ""}`}>
              <div className="g-bub">{displayText(m.text)}</div>
              {m.options.length > 0 && (
                <div className="g-opts">
                  {m.options.map((o) => (
                    <button key={o} type="button" className="g-btn sm" disabled={busy || !live} onClick={() => send("select", { option: o, step: m.step_id })}>
                      {displayText(o)}
                    </button>
                  ))}
                  {!live && m.step_id !== currentStep && (
                    <button type="button" className="g-link" disabled={busy} onClick={() => send("goto", { step: m.step_id })}>
                      修改
                    </button>
                  )}
                </div>
              )}
            </div>
          );
        })}
        {busy && (
          <div className="g-dots" aria-label="處理中">
            <i />
            <i />
            <i />
          </div>
        )}
        <div ref={end} />
      </div>
      <form
        className="g-composer"
        onSubmit={(e) => {
          e.preventDefault();
          if (!text.trim() || busy) return;
          onAsk(text.trim());
          setText("");
        }}
      >
        <input value={text} onChange={(e) => setText(e.target.value)} placeholder="輸入問題" />
        <button type="submit" className="g-btn primary" disabled={busy || !text.trim()}>
          送出
        </button>
      </form>
    </section>
  );
}
