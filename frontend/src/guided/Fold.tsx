// 複製自 web/src/business/ui.tsx 的 Fold（收合區），改了什麼：class 加 g- 前綴；另外加 F-282「AI 做了什麼」與「依據」兩個收合區（README 23.2.4）。
// 依據：點了用 onOpenBasis 開知識庫那一段（規則代碼、文件代碼只出現在這裡，鐵律 35）。
import { useState, type ReactNode } from "react";
import type { Basis } from "./types";

export function Fold({ title, count, children, defaultOpen = false }: { title: string; count?: number; children: ReactNode; defaultOpen?: boolean }) {
  const [open, setOpen] = useState(defaultOpen);
  return (
    <div className="g-fold">
      <button type="button" className="g-fold-h" aria-expanded={open} onClick={() => setOpen(!open)}>
        <i>{open ? "▾" : "▸"}</i>
        {title}
        {count !== undefined && <em>{count}</em>}
      </button>
      {open && <div className="g-fold-b">{children}</div>}
    </div>
  );
}

export function AiDid({ lines, basis, onOpenBasis }: { lines: string[]; basis: Basis[]; onOpenBasis?: (b: Basis) => void }) {
  return (
    <>
      {lines.length > 0 && (
        <Fold title="AI 做了什麼" count={lines.length}>
          <ul className="g-did">
            {lines.map((l, i) => (
              <li key={i}>{l}</li>
            ))}
          </ul>
        </Fold>
      )}
      {basis.length > 0 && (
        <Fold title="依據" count={basis.length}>
          <ul className="g-did">
            {basis.map((b, i) => (
              <li key={i}>
                {b.doc_id && onOpenBasis ? (
                  <button type="button" className="g-link" onClick={() => onOpenBasis(b)}>
                    {b.code ? `${b.code} ` : ""}
                    {b.title}
                  </button>
                ) : (
                  <span>
                    {b.code ? `${b.code} ` : ""}
                    {b.title}
                  </span>
                )}
              </li>
            ))}
          </ul>
        </Fold>
      )}
    </>
  );
}
