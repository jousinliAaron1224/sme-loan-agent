// 很小的 markdown 顯示器：標題、表格、條列、引用、段落，行內的 **粗體** 與 `程式碼`（F-246）。
// 只給知識庫文件用（內容是 repo 裡的虛構文件），不解析 HTML、不用 dangerouslySetInnerHTML、不加套件。
// highlight＝某個標題文字（段落的 section 最後一層）：那個標題到下一個同級或更高級標題之間包成 .md-hl（F-245 標亮）。

import type { ReactNode } from "react";

const cells = (line: string) => line.trim().replace(/^\||\|$/g, "").split("|").map((c) => c.trim());
const isSeparator = (line: string) => /^\|?\s*:?-{2,}/.test(line.trim());
const HEADING = /^(#{1,6})\s+(.+?)\s*#*$/;
const LIST = /^(\d+\.|[-*])\s+/;
const INLINE = /\*\*(.+?)\*\*|`([^`]+)`/g;

/** 行內格式：**粗體** → <strong>、`程式碼` → <code>；其他照原文 */
export function inline(text: string, keyPrefix = ""): ReactNode[] {
  const out: ReactNode[] = [];
  let last = 0;
  for (const m of text.matchAll(INLINE)) {
    const at = m.index ?? 0;
    if (at > last) out.push(text.slice(last, at));
    out.push(m[1] !== undefined ? <strong key={`${keyPrefix}b${at}`}>{m[1]}</strong> : <code key={`${keyPrefix}c${at}`} className="md-code">{m[2]}</code>);
    last = at + m[0].length;
  }
  if (last < text.length) out.push(text.slice(last));
  return out;
}

interface Block {
  node: ReactNode;
  level?: number; // 標題才有
  title?: string;
}

export function Markdown({ text, className, highlight }: { text: string; className?: string; highlight?: string }) {
  const blocks: Block[] = [];
  const lines = text.split("\n");
  let i = 0;
  while (i < lines.length) {
    const start = i;
    const line = lines[i].trim();
    if (!line) {
      i++;
      continue;
    }
    const h = HEADING.exec(line);
    if (h) {
      const level = Math.min(h[1].length + 2, 6); // # → h3，避免比頁面標題大
      const Tag = `h${level}` as "h3";
      blocks.push({ node: <Tag key={`h${start}`} className="md-heading">{inline(h[2])}</Tag>, level: h[1].length, title: h[2] });
      i++;
    } else if (line.startsWith("|")) {
      const rows: string[] = [];
      while (i < lines.length && lines[i].trim().startsWith("|")) rows.push(lines[i++]);
      const [head, ...rest] = rows;
      blocks.push({
        node: (
          <table key={`t${start}`} className="md-table">
            <thead>
              <tr>{cells(head).map((c, j) => <th key={j}>{inline(c)}</th>)}</tr>
            </thead>
            <tbody>
              {rest.filter((r) => !isSeparator(r)).map((r, k) => (
                <tr key={k}>{cells(r).map((c, j) => <td key={j}>{inline(c)}</td>)}</tr>
              ))}
            </tbody>
          </table>
        ),
      });
    } else if (LIST.test(line)) {
      const ordered = /^\d+\./.test(line);
      const items: string[] = [];
      while (i < lines.length && LIST.test(lines[i].trim())) items.push(lines[i++].trim().replace(LIST, ""));
      const List = ordered ? "ol" : "ul";
      blocks.push({ node: <List key={`l${start}`} className="md-list">{items.map((t, k) => <li key={k}>{inline(t)}</li>)}</List> });
    } else if (line.startsWith(">")) {
      const quote: string[] = [];
      while (i < lines.length && lines[i].trim().startsWith(">")) quote.push(lines[i++].trim().replace(/^>\s?/, ""));
      blocks.push({ node: <blockquote key={`q${start}`} className="md-quote">{inline(quote.join("\n"))}</blockquote> });
    } else {
      const para: string[] = [];
      while (i < lines.length) {
        const l = lines[i].trim();
        if (!l || HEADING.test(l) || l.startsWith("|") || LIST.test(l) || l.startsWith(">")) break;
        para.push(l);
        i++;
      }
      blocks.push({ node: <p key={`p${start}`} className="md-p">{inline(para.join("\n"))}</p> });
    }
  }

  // 標亮：找到 highlight 那個標題，包到下一個同級或更高級的標題為止
  const out: ReactNode[] = [];
  const hl = highlight?.trim();
  for (let k = 0; k < blocks.length; k++) {
    const b = blocks[k];
    if (hl && b.level !== undefined && b.title === hl) {
      const group: ReactNode[] = [b.node];
      while (k + 1 < blocks.length && !(blocks[k + 1].level !== undefined && blocks[k + 1].level! <= b.level)) group.push(blocks[++k].node);
      out.push(<section key={`hl${k}`} className="md-hl">{group}</section>);
    } else {
      out.push(b.node);
    }
  }
  return <div className={className}>{out}</div>;
}
