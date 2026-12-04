// 右下角「問 AI」抽屜（設計原則 3：對話是輔助，關掉也能把流程做完）。沿用 ChatPanel 與出處抽屜。
import { useRef, useState } from "react";
import { ChatPanel } from "../components/ChatPanel";
import { CitationDrawer } from "../components/CitationDrawer";
import { navigate } from "../router";
import type { ChatItem, Citation } from "../types";
import { mkApi } from "./marketingApi";

const SAMPLES = ["為什麼「穩穩領息」不能用？", "R-MK05 剔除的人可以加回嗎？", "幫我把 LINE 文案改溫和一點"];

export function AskAi({ sessionId, label }: { sessionId: string; label: string }) {
  const [open, setOpen] = useState(false);
  const [items, setItems] = useState<ChatItem[]>([]);
  const [busy, setBusy] = useState(false);
  const [citation, setCitation] = useState<Citation | null>(null);
  const seq = useRef(1);
  const push = (role: ChatItem["role"], text: string, citations?: Citation[]) =>
    setItems((prev) => [...prev, { id: seq.current++, role, text, citations }]);

  const send = async (text: string) => {
    push("user", text);
    setBusy(true);
    try {
      await mkApi().chat(sessionId, text, (e) => {
        if (e.type === "message") push("assistant", e.text, e.citations);
        if (e.type === "error") push("error", e.message);
      });
    } catch (err) {
      push("error", `連線錯誤：${(err as Error).message}`);
    } finally {
      setBusy(false);
    }
  };

  if (!open)
    return (
      <button className="mk-ask-fab" onClick={() => setOpen(true)} disabled={!sessionId}>
        問 AI
      </button>
    );
  return (
    <div className="mk-ask" role="dialog" aria-label="問 AI">
      <div className="mk-ask-h">
        <b>問 AI</b>
        <span className="mk-muted">{label}</span>
        <button className="mk-ask-x" aria-label="關閉" onClick={() => setOpen(false)}>
          ×
        </button>
      </div>
      <div className="mk-ask-body">
        <ChatPanel items={items} pending={[]} busy={busy} isBusiness={false} onSend={send} onDecide={() => undefined}
          onOpenCitation={setCitation} samples={SAMPLES} placeholder="例如：這句為什麼沒過預檢？" />
        {citation && (
          <CitationDrawer citation={citation} onClose={() => setCitation(null)}
            onOpenDoc={(docId, hl) => navigate("kb", { doc: docId, ...(hl ? { hl } : {}), from: "marketing" })} />
        )}
      </div>
    </div>
  );
}
