// 「問 AI」抽屜（15.0 第 3 點：對話是輔助，關掉也能做完整個流程）。沿用 components/ChatPanel。
import { useRef, useState } from "react";
import { ChatPanel } from "../components/ChatPanel";
import type { ChatItem } from "../types";
import type { ServiceQaApi } from "./serviceQaApi";

const SAMPLES = ["這通為什麼算不當推銷？", "QA-04 為什麼要回電？", "QA-02 的身分核對哪裡錯？"];

export function AskAiDrawer({ api, sessionId, callId }: { api: ServiceQaApi; sessionId: string; callId: string }) {
  const [open, setOpen] = useState(false);
  const [items, setItems] = useState<ChatItem[]>([]);
  const [busy, setBusy] = useState(false);
  const seq = useRef(1);
  const push = (role: ChatItem["role"], text: string) => setItems((prev) => [...prev, { id: seq.current++, role, text }]);

  const send = async (text: string) => {
    push("user", text);
    if (!sessionId) {
      push("error", "還沒有品檢 session：請先按「批次品檢」。");
      return;
    }
    setBusy(true);
    try {
      await api.chat(sessionId, callId ? `（目前在看通話 ${callId}）${text}` : text, (e) => {
        if (e.type === "message") push("assistant", e.text);
        if (e.type === "error") push("error", e.message);
      });
    } catch (err) {
      push("error", `連線錯誤：${(err as Error).message}`);
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      {!open && (
        <button className="sq-ask-fab" onClick={() => setOpen(true)}>
          問 AI
        </button>
      )}
      {open && (
        <div className="sq-ask" role="dialog" aria-label="問 AI">
          <div className="sq-ask-head">
            <b>問 AI</b>
            <small className="muted">分數由程式算；AI 只解釋、不改分數</small>
            <button className="sq-ask-close" onClick={() => setOpen(false)} aria-label="關閉">
              ×
            </button>
          </div>
          <ChatPanel
            items={items}
            pending={[]}
            busy={busy}
            isBusiness={false}
            onSend={send}
            onDecide={() => undefined}
            onOpenCitation={() => undefined}
            samples={SAMPLES}
            placeholder="問這通通話的事…"
          />
        </div>
      )}
    </>
  );
}
