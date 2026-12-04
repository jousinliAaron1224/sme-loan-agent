// 原文片段 → 在文件上標色（逐頁文字模式、PDF 文字層共用）。比對時忽略空白、全半形（NFKC），回傳原始文字的位置。
import type { ReactNode } from "react";
import type { CpFinding } from "./types";

export interface Mark {
  id: string;          // finding_id 或 ob_id
  quote: string;
  page: number;        // 0＝不限頁
  cls: string;         // cp-mark-block／cp-mark-warn／cp-mark-ok…
  title: string;       // 滑鼠移上去看到的（哪一條規則）
}

/** 正規化後的字串，以及每個正規化字元對應的原始位置 */
function normalizeMap(text: string): { norm: string; map: number[] } {
  let norm = "";
  const map: number[] = [];
  for (let i = 0; i < text.length; i++) {
    const ch = text[i];
    if (/\s/.test(ch)) continue;
    const n = ch.normalize("NFKC").toLowerCase();
    for (const c of n) {
      if (/\s/.test(c)) continue;
      norm += c;
      map.push(i);
    }
  }
  return { norm, map };
}

/** 在 text 裡找 quote，回傳 [start, end)；找不到回 null */
export function findRange(text: string, quote: string): [number, number] | null {
  if (!quote) return null;
  const exact = text.indexOf(quote);
  if (exact >= 0) return [exact, exact + quote.length];
  const t = normalizeMap(text);
  const q = normalizeMap(quote).norm;
  if (!q) return null;
  const k = t.norm.indexOf(q);
  if (k < 0) return null;
  return [t.map[k], t.map[k + q.length - 1] + 1];
}

/** 找出一頁所有標記的範圍（重疊的只留先出現的，BLOCK 排前面） */
export function rangesFor(text: string, marks: Mark[]): { start: number; end: number; mark: Mark }[] {
  const out: { start: number; end: number; mark: Mark }[] = [];
  for (const m of marks) {
    const r = findRange(text, m.quote);
    if (!r) continue;
    if (out.some((o) => r[0] < o.end && r[1] > o.start)) continue;
    out.push({ start: r[0], end: r[1], mark: m });
  }
  return out.sort((a, b) => a.start - b.start);
}

export function markClass(f: Pick<CpFinding, "severity" | "decision">): string {
  if (f.decision === "reject") return "cp-mark-off";
  return f.severity === "BLOCK" ? "cp-mark-block" : f.severity === "WARN" ? "cp-mark-warn" : "cp-mark-info";
}

export function findingMarks(findings: CpFinding[]): Mark[] {
  const order = { BLOCK: 0, WARN: 1, INFO: 2 } as const;
  return [...findings]
    .sort((a, b) => order[a.severity] - order[b.severity])
    .filter((f) => f.quote)
    .map((f) => ({ id: f.finding_id, quote: f.quote, page: f.page, cls: markClass(f), title: `${f.severity} ${f.rule_id ?? "AI 判讀"}：${f.message}` }));
}

/** 文字 → 帶 <mark> 的 React 節點 */
export function renderMarked(text: string, marks: Mark[], onPick?: (id: string) => void, active?: string): ReactNode[] {
  const parts: ReactNode[] = [];
  let last = 0;
  for (const r of rangesFor(text, marks)) {
    if (r.start > last) parts.push(text.slice(last, r.start));
    parts.push(
      <mark key={`${r.mark.id}-${r.start}`} className={`cp-mark ${r.mark.cls}${active === r.mark.id ? " cp-mark-active" : ""}`}
        data-mid={r.mark.id} title={r.mark.title} onClick={() => onPick?.(r.mark.id)}>
        {text.slice(r.start, r.end)}
      </mark>,
    );
    last = r.end;
  }
  if (last < text.length) parts.push(text.slice(last));
  return parts;
}
