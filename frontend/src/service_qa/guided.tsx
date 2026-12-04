// F-295 客服品質引導式工作頁（變更文件 7.6，文件型）：中間是目前那通的逐字稿（既有 CallTranscript），右邊是步驟。
// 案件固定是 "today"（今日這一批通話）；逐字稿跟著步驟裡選到／正在處理的那通走，捲到問題那一句。
// 第五份 F-329：步驟沒有指到任何一通時（例如今日摘要），中間照樣顯示最後處理的那一通；從沒選過時只放淡色線條圖示、不放字。
import { useEffect, useRef, useState } from "react";
import { GuidedPage, type GuidedConfig } from "../guided/GuidedPage";
import type { GuidedState } from "../guided/types";
import { CallTranscript, type Focus } from "./CallTranscript";
import { realApi } from "./serviceQaApi";
import "./service_qa.css";
import type { QaCallDetail } from "./types";

/** 目前步驟指到哪一通、哪個時間點 */
function pointer(state: GuidedState): { callId: string; time: number | null } {
  const step = state.steps.find((s) => s.open);
  for (const c of step?.components ?? []) {
    if (c.type === "finding" && c.data?.key) return { callId: String(c.data.key), time: c.data.time ?? null };
    if (c.type === "cards") {
      const id = c.data?.value || c.data?.items?.[0]?.id;
      if (id) return { callId: String(id), time: null };
    }
    if (c.type === "doc_preview" && c.data?.sections?.[0]?.key) return { callId: String(c.data.sections[0].key), time: null };
  }
  return { callId: "", time: null };
}

/** 淡色線條圖示（中間空白狀態，不放說明文字） */
function EmptyIcon() {
  return (
    <div className="sq-empty sq-empty-icon" aria-hidden="true">
      <svg width="96" height="96" viewBox="0 0 96 96" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round">
        <rect x="18" y="14" width="60" height="68" rx="6" />
        <line x1="30" y1="32" x2="66" y2="32" />
        <line x1="30" y1="44" x2="66" y2="44" />
        <line x1="30" y1="56" x2="54" y2="56" />
      </svg>
    </div>
  );
}

function TranscriptDoc({ state }: { state: GuidedState }) {
  const now = pointer(state);
  const last = useRef<{ callId: string; time: number | null }>({ callId: "", time: null });
  if (now.callId) last.current = now;
  const { callId, time } = now.callId ? now : last.current;
  const [call, setCall] = useState<QaCallDetail | null>(null);
  const [focus, setFocus] = useState<Focus | null>(null);
  const [err, setErr] = useState("");
  useEffect(() => {
    if (!callId) {
      setCall(null);
      return;
    }
    let alive = true;
    setErr("");
    realApi
      .call(callId)
      .then((c) => {
        if (!alive) return;
        setCall(c);
        if (time != null) setFocus({ time, nonce: Date.now() });
      })
      .catch((e: Error) => alive && setErr(e.message));
    return () => {
      alive = false;
    };
  }, [callId, time, state]);
  if (err) return <div className="sq-empty">{err}</div>;
  if (!callId || !call) return <EmptyIcon />;
  return <CallTranscript call={call} focus={focus} onJump={(t) => setFocus({ time: t, nonce: Date.now() })} />;
}

export const config: GuidedConfig = {
  module: "service_qa",
  layout: "doc",
  defaultId: "today",
  loadList: async () => {
    try {
      const r = await realApi.calls();
      const done = r.calls.filter((c) => c.status === "scored");
      const sub = done.length ? `${done.length} 通已品檢` : `${r.calls.length} 通待品檢`;
      return [{ label: "今日品檢", items: [{ id: "today", title: `今日通話 ${r.calls.length} 通`, sub }] }];
    } catch {
      return [{ label: "今日品檢", items: [{ id: "today", title: "今日通話" }] }];
    }
  },
  renderDoc: (state) => <TranscriptDoc state={state} />,
};

export default function ServiceQaGuided({ subjectId }: { subjectId?: string }) {
  return <GuidedPage config={config} subjectId={subjectId} />;
}
