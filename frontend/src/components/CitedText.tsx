import type { Citation } from "../types";

// 把回覆裡的 [KB-POL-02-03]（或 [KB-POL-02-03, KB-PROD-WP007-02]）變成出處標籤（F-13）。
// 有效的可以點開出處抽屜；這一輪沒搜到的 ID 顯示灰色「出處無效」（T-HN-013 的檢查結果）。

const BRACKET = /\[([^[\]]*KB-[A-Z]+-[A-Z]*\d{2,3}-\d{2}[^[\]]*)\]/g;
const ID = /KB-[A-Z]+-[A-Z]*\d{2,3}-\d{2}/g;

export function CitedText({ text, citations, onOpen }: { text: string; citations: Citation[]; onOpen: (c: Citation) => void }) {
  const byId = new Map(citations.map((c) => [c.id, c]));
  const parts: React.ReactNode[] = [];
  let last = 0;
  for (const m of text.matchAll(BRACKET)) {
    parts.push(text.slice(last, m.index));
    for (const id of m[1].match(ID) ?? []) {
      const c = byId.get(id) ?? { id, valid: false, passage: null };
      parts.push(
        c.valid ? (
          <button key={`${m.index}-${id}`} className="cite" title={c.passage ? `${c.passage.title}／${c.passage.section}` : id} onClick={() => onOpen(c)}>
            {id}
          </button>
        ) : (
          <span key={`${m.index}-${id}`} className="cite cite-invalid" title="這一輪沒有搜到這個出處">
            {id} 出處無效
          </span>
        ),
      );
    }
    last = (m.index ?? 0) + m[0].length;
  }
  parts.push(text.slice(last));
  return <>{parts}</>;
}
