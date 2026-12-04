import { useEffect, useRef, useState } from "react";
import { api } from "../api";
import type { KBDocDetail, KBDocSummary } from "../types";
import { displayBody, displayName, displayText } from "../lib/displayText";
import { Markdown } from "./Markdown";

// 知識庫分頁（F-17）：列出所有文件，點進去看全文與段落 id。讓評審看到「AI 的根據都在這裡」。
// 工作台裡的知識庫分頁還在用；知識庫頁（#/kb）改成對話式（F-245），只用下面的 KbDocView。

const AUDIENCE: Record<string, string> = { individual: "個人", business: "企業" };

/** 一份文件的檢視：標題、基本資料、段落膠囊（點了捲到那段）、內文（Markdown，標亮 highlight 那段所在的章節）。
 *  nonce 變了就再捲一次（同一個引用點第二次也會捲回去）。 */
export function KbDocView({ docId, highlight, nonce = 0 }: { docId: string; highlight: string; nonce?: number }) {
  const [doc, setDoc] = useState<KBDocDetail | null>(null);
  const [error, setError] = useState("");
  const [active, setActive] = useState(highlight);
  const [tick, setTick] = useState(0);
  const box = useRef<HTMLDivElement>(null);

  useEffect(() => {
    setActive(highlight);
  }, [highlight, nonce]);

  useEffect(() => {
    if (!docId) return;
    let alive = true;
    setDoc(null);
    setError("");
    api.kbDoc(docId).then((d) => alive && setDoc(d)).catch((e: Error) => alive && setError(e.message));
    return () => {
      alive = false;
    };
  }, [docId]);

  // 文件載好、或換了標亮的段落 → 捲到標亮的章節（沒有章節就捲到段落膠囊）
  useEffect(() => {
    if (!doc || !active) return;
    const el = box.current?.querySelector(".md-hl") ?? box.current?.querySelector(".cite-active");
    el?.scrollIntoView({ behavior: "smooth", block: "start" });
  }, [doc, active, nonce, tick]);

  if (error) return <p className="error-text">{error}</p>;
  if (!doc) return <p className="muted">載入中…</p>;
  const section = doc.passage_list.find((p) => p.id === active)?.section ?? "";
  const heading = section.split(" > ").pop() ?? "";
  return (
    <div ref={box}>
      <h2>{displayName(doc.title)}</h2>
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
          <button key={p.id} type="button" className={`cite${p.id === active ? " cite-active" : ""}`} title={displayText(p.section)}
            onClick={() => { setActive(p.id); setTick((t) => t + 1); }}>
            {p.id}
          </button>
        ))}
      </div>
      {/* 第五份 F-354：正文經過顯示過濾（隱藏「本文件為黑客松示範用…」那行、「示範銀行」→「本行」）；標亮的章節名稱用同一個過濾比對 */}
      <Markdown text={displayBody(doc.body)} className="kb-body" highlight={displayText(heading)} />
    </div>
  );
}

export function KnowledgePanel({ docId, highlight, onSelect }: { docId: string; highlight: string; onSelect: (id: string) => void }) {
  const [docs, setDocs] = useState<KBDocSummary[]>([]);
  const [error, setError] = useState("");

  useEffect(() => {
    api.kbDocs().then(setDocs).catch((e: Error) => setError(e.message));
  }, []);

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
        {docId ? <KbDocView docId={docId} highlight={highlight} /> : <p className="muted">左邊選一份文件。</p>}
      </article>
    </div>
  );
}
