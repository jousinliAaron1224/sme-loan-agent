// F-294 投研報告引導式工作頁（變更文件 7.5，文件型）：中間是月報本體（既有 ReportView），右邊是步驟。
// 審稿意見那一步捲到被問的段落；起草步驟按「前往該段」捲到那段；客戶版與法遵、送主管發布兩步預設看客戶版，可切回理專版。
import { useEffect, useState } from "react";
import { authFetch } from "../api";
import { GuidedPage, type GuidedConfig } from "../guided/GuidedPage";
import type { GuidedState } from "../guided/types";
import { ReportView } from "./ReportView";
import { researchApi } from "./researchApi";
import "./research.css";
import type { Edition, ResearchReport } from "./types";

const api = researchApi(false);
const CLIENT_STEPS = ["client", "publish"];

function focusOf(state: GuidedState): string {
  const step = state.steps.find((s) => s.open);
  const f = step?.components.find((c) => c.type === "finding");
  if (f?.data?.section_id) return String(f.data.section_id);
  // 第五份 F-374：起草步驟每個問題的「前往該段」（choice，選了 value 才有值）
  const g = step?.components.find((c) => c.type === "choice" && c.data?.section_id && c.data?.value);
  return g ? String(g.data.section_id) : "";
}

function ReportDoc({ state, refresh }: { state: GuidedState; refresh: () => void }) {
  const [report, setReport] = useState<ResearchReport | null>(null);
  const [edition, setEdition] = useState<Edition>("advisor");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const id = state.subject_id;
  useEffect(() => {
    setEdition(CLIENT_STEPS.includes(state.at) ? "client" : "advisor");
  }, [state.at]);
  useEffect(() => {
    let alive = true;
    api
      .get(id)
      .then((r) => alive && setReport(r))
      .catch((e: Error) => alive && setErr(e.message));
    return () => {
      alive = false;
    };
  }, [id, state]);
  if (err) return <div style={{ padding: 24 }}>{err}</div>;
  if (!report) return <div style={{ padding: 24 }}>讀取報告中…</div>;
  const hasClient = (report.client_version?.sections?.length ?? 0) > 0;
  const editable = state.stage !== "submitted" && report.status !== "published";
  return (
    <div>
      {hasClient && (
        <div style={{ display: "flex", gap: 8, padding: "8px 16px" }}>
          {(["advisor", "client"] as Edition[]).map((e) => (
            <button key={e} type="button" className={edition === e ? "primary" : ""} onClick={() => setEdition(e)}>
              {e === "advisor" ? "理專版" : "客戶版"}
            </button>
          ))}
        </div>
      )}
      <ReportView
        report={report}
        edition={hasClient ? edition : "advisor"}
        editable={editable}
        busy={busy}
        focus={focusOf(state)}
        onSaveView={async (sectionId, text) => {
          setReport(await api.patchSection(id, sectionId, { view: text }));
          // 第五份 F-372：儲存後重跑規則檢查（純程式，不呼叫模型）；有 BLOCK 時該段下方顯示一行中文
          await authFetch(`/api/research/reports/${encodeURIComponent(id)}/check`, { method: "POST" }).catch(() => undefined);
          setReport(await api.get(id));
          refresh();
        }}
        onRewrite={(sectionId, instruction) => {
          setBusy(true);
          api
            .rewrite(id, sectionId, instruction, () => undefined)
            .then(() => api.get(id).then(setReport))
            .catch((e: Error) => setErr(e.message))
            .finally(() => {
              setBusy(false);
              refresh();
            });
        }}
      />
    </div>
  );
}

export const config: GuidedConfig = {
  module: "research",
  layout: "doc",
  defaultId: "RS-2026-11",
  loadList: async () => {
    const rows = await api.list();
    const groups = new Map<string, { id: string; title: string; sub?: string }[]>();
    for (const r of rows) {
      const k = r.status_label || r.status;
      groups.set(k, [...(groups.get(k) ?? []), { id: r.report_id, title: `${r.report_id} ${r.title}`, sub: `資料基準日 ${r.as_of}` }]);
    }
    return [...groups.entries()].map(([label, items]) => ({ label, items }));
  },
  renderDoc: (state, refresh) => <ReportDoc state={state} refresh={refresh} />,
};

export default function ResearchGuided({ subjectId }: { subjectId?: string }) {
  return <GuidedPage config={config} subjectId={subjectId} />;
}
