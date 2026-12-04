import { useEffect, useState } from "react";
import { api } from "../api";
import type { KBDocDetail, KBDocSummary } from "../types";
import { Markdown } from "./Markdown";

// 知識庫分頁（F-17）：列出所有文件，點進去看全文與段落 id。讓評審看到「AI 的根據都在這裡」。

const AUDIENCE: Record<string, string> = { individual: "個人", business: "企業" };

export function KnowledgePanel({ docId, highlight, onSelect }: { docId: string; highlight: string; onSelect: (id: string) => void }) {
  const [docs, setDocs] = useState<KBDocSummary[]>([]);
  const [doc, setDoc] = useState<KBDocDetail | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    api.kbDocs().then(setDocs).catch((e: Error) => setError(e.message));
  }, []);

  useEffect(() => {
    if (!docId) return;
    setDoc(null);
    api.kbDoc(docId).then(setDoc).catch((e: Error) => setError(e.message));
  }, [docId]);

  return (
    <div className="kb">
      <nav className="kb-list">
        <h2>銀行文件（{docs.length} 份）</h2>
        <p className="muted">Agent 回答銀行規定時只能根據這些文件，並標出處。全部為虛構示範資料。</p>
        {error && <p className="error-text">{error}</p>}
        {docs.map((d) => (
          <button key={d.doc_id} className={`kb-item${d.doc_id === docId ? " active" : ""}`} onClick={() => onSelect(d.doc_id)}>
            <span className="kb-item-title">
              <b>{d.doc_id}</b> {d.title}
            </span>
            <span className="kb-item-meta">
              {d.category}・{d.audience.map((a) => AUDIENCE[a] ?? a).join("／")}・{d.version}・{d.effective_date} 生效
            </span>
          </button>
        ))}
      </nav>
      <article className="kb-doc">
        {!docId && <p className="muted">左邊選一份文件。</p>}
        {docId && !doc && !error && <p className="muted">載入中…</p>}
        {doc && (
          <>
            <h2>{doc.title}</h2>
            <dl className="drawer-meta">
              <dt>文件</dt>
              <dd>{doc.doc_id}</dd>
              <dt>分類</dt>
              <dd>{doc.category}</dd>
              <dt>對象</dt>
              <dd>{doc.audience.map((a) => AUDIENCE[a] ?? a).join("／")}</dd>
              <dt>版本</dt>
              <dd>{doc.version}</dd>
              <dt>生效日</dt>
              <dd>{doc.effective_date}</dd>
            </dl>
            <div className="kb-passages">
              <span className="muted">段落（出處 id）：</span>
              {doc.passage_list.map((p) => (
                <span key={p.id} className={`cite${p.id === highlight ? " cite-active" : ""}`} title={p.section}>
                  {p.id}
                </span>
              ))}
            </div>
            <Markdown text={doc.body} className="kb-body" />
          </>
        )}
      </article>
    </div>
  );
}
