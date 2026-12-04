// 對話框（修改密碼、重設密碼確認共用）：點背景或按 Esc 關閉
import { useEffect, type ReactNode } from "react";
import "./auth.css";

export function Modal({ title, onClose, children }: { title: string; onClose: () => void; children: ReactNode }) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [onClose]);
  return (
    <div className="auth-modal-back" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className="auth-modal" role="dialog" aria-modal="true" aria-label={title}>
        <div className="auth-modal-head">
          <h2>{title}</h2>
          <button type="button" className="auth-modal-x" aria-label="關閉" onClick={onClose}>
            ×
          </button>
        </div>
        {children}
      </div>
    </div>
  );
}
