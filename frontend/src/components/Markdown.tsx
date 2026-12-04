// 很小的 markdown 顯示器：標題、表格、條列、引用、段落。只給知識庫文件用（內容是 repo 裡的虛構文件），
// 不解析 HTML、不用 dangerouslySetInnerHTML。

const cells = (line: string) => line.trim().replace(/^\||\|$/g, "").split("|").map((c) => c.trim());
const isSeparator = (line: string) => /^\|?\s*:?-{2,}/.test(line.trim());
const HEADING = /^(#{1,6})\s+(.+?)\s*#*$/;
const LIST = /^(\d+\.|[-*])\s+/;

export function Markdown({ text, className }: { text: string; className?: string }) {
  const out: React.ReactNode[] = [];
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
      out.push(<Tag key={`h${start}`} className="md-heading">{h[2]}</Tag>);
      i++;
    } else if (line.startsWith("|")) {
      const rows: string[] = [];
      while (i < lines.length && lines[i].trim().startsWith("|")) rows.push(lines[i++]);
      const [head, ...rest] = rows;
      out.push(
        <table key={`t${start}`} className="md-table">
          <thead>
            <tr>{cells(head).map((c, j) => <th key={j}>{c}</th>)}</tr>
          </thead>
          <tbody>
            {rest.filter((r) => !isSeparator(r)).map((r, k) => (
              <tr key={k}>{cells(r).map((c, j) => <td key={j}>{c}</td>)}</tr>
            ))}
          </tbody>
        </table>,
      );
    } else if (LIST.test(line)) {
      const ordered = /^\d+\./.test(line);
      const items: string[] = [];
      while (i < lines.length && LIST.test(lines[i].trim())) items.push(lines[i++].trim().replace(LIST, ""));
      const List = ordered ? "ol" : "ul";
      out.push(<List key={`l${start}`} className="md-list">{items.map((t, k) => <li key={k}>{t}</li>)}</List>);
    } else if (line.startsWith(">")) {
      const quote: string[] = [];
      while (i < lines.length && lines[i].trim().startsWith(">")) quote.push(lines[i++].trim().replace(/^>\s?/, ""));
      out.push(<blockquote key={`q${start}`} className="md-quote">{quote.join("\n")}</blockquote>);
    } else {
      const para: string[] = [];
      while (i < lines.length) {
        const l = lines[i].trim();
        if (!l || HEADING.test(l) || l.startsWith("|") || LIST.test(l) || l.startsWith(">")) break;
        para.push(l);
        i++;
      }
      out.push(<p key={`p${start}`} className="md-p">{para.join("\n")}</p>);
    }
  }
  return <div className={className}>{out}</div>;
}
