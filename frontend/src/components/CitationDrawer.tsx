import type { Citation } from "../types";
import { Markdown } from "./Markdown";

// 右側出處抽屜（F-13）：文件名、版本、生效日、章節路徑與那一段原文（標亮）

export function CitationDrawer({
  citation,
  onClose,
  onOpenDoc,
}: {
  citation: Citation;
  onClose: () => void;
  onOpenDoc: (docId: string, passageId: string) => void;
}) {
  const p = citation.passage;
  return (
    <div className="drawer" role="dialog" aria-label={`出處 ${citation.id}`}>
      <div className="drawer-head">
        <span className="cite">{citation.id}</span>
        <button className="drawer-close" onClick={onClose} aria-label="關閉">
          ✕
        </button>
      </div>
      {p ? (
        <>
          <h3>{p.title}</h3>
          <dl className="drawer-meta">
            <dt>文件</dt>
            <dd>{p.doc_id}</dd>
            <dt>版本</dt>
            <dd>{p.version}</dd>
            <dt>生效日</dt>
            <dd>{p.effective_date}</dd>
            <dt>章節</dt>
            <dd>{p.section}</dd>
          </dl>
          <div className="drawer-label">引用的段落</div>
          <Markdown key={p.id} text={p.text} className="passage" />
          <button className="link-button" onClick={() => onOpenDoc(p.doc_id, p.id)}>
            看整份文件 →
          </button>
          <p className="muted">示範銀行文件，內容皆為虛構。</p>
        </>
      ) : (
        <p className="muted">這一輪沒有搜到這個出處，可能是模型寫錯了 ID。</p>
      )}
    </div>
  );
}
