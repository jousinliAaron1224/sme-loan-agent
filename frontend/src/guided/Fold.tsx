// 複製自 web/src/business/ui.tsx 的 Fold（收合區），改了什麼：class 加 g- 前綴。
// 第五份 F-348：F-282 的兩個收合區（AI 做了什麼、依據）全後台不顯示，元件已拿掉（後端照樣產生 ai_did／basis）。
import { useState, type ReactNode } from "react";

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
