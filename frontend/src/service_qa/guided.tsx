// F-295 客服品質引導式工作頁（變更文件 7.6，文件型）：中間是目前那通的逐字稿（既有 CallTranscript），右邊是步驟。
// 案件固定是 "today"（今日這一批通話）；逐字稿跟著步驟裡選到／正在處理的那通走，捲到問題那一句。
import { useEffect, useState } from "react";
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

function TranscriptDoc({ state }: { state: GuidedState }) {
  const { callId, time } = pointer(state);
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
  if (!callId || !call)
    return (
      <div className="sq-empty" style={{ padding: 24 }}>
        品檢完成後，這裡顯示目前處理那一通的逐字稿（已遮罩）。
      </div>
    );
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
