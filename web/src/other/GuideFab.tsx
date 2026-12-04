// F-275：#/personal、#/business 右下角「問 AI 小幫手」圓形按鈕，點了打開側邊抽屜（同一個對話元件，帶入目前所在頁面）。
import { useEffect, useState } from "react";
import { IconChat } from "../site/Icons";
import { GuideChat } from "./GuideChat";

export function GuideFab({ page }: { page: "personal" | "business" }) {
  const [open, setOpen] = useState(false);
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setOpen(false);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open]);
  return (
    <>
      {!open && (
        <button className="guide-fab" onClick={() => setOpen(true)} aria-label="問 AI 小幫手">
          <IconChat size={26} />
          <span className="guide-fab-label">問 AI 小幫手</span>
        </button>
      )}
      {open && (
        <div className="guide-drawer-scrim" onClick={() => setOpen(false)}>
          <aside className="guide-drawer" onClick={(e) => e.stopPropagation()} aria-label="AI 小幫手">
            <GuideChat key={page} page={page} onClose={() => setOpen(false)} onNavigate={() => setOpen(false)} />
          </aside>
        </div>
      )}
    </>
  );
}
