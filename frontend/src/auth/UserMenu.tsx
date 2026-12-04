// F-87 右上使用者按鈕與選單。介面約定：沒有 props，外框 AppShell 直接放。
// 照法巴版 auth.js 的 renderUser：最上方個人資訊整塊可點到個人帳戶；「修改密碼」開對話框（R.pwDialog）；「登出」。
// 外觀／語言切換、AI 設定不搬；管理員多「帳號管理」「其他示範 › 流程 R」。
import { useEffect, useRef, useState } from "react";
import { href, navigate } from "../router";
import { useAuth } from "./AuthContext";
import { AdminDialogs, AdminMenuItems } from "./AdminTools";
import { Avatar } from "./Avatar";
import { Modal } from "./Modal";
import { PasswordForm } from "./PasswordForm";
import { roleDept, roleName } from "./roles";
import "./auth.css";

export function UserMenu() {
  const { me, logout } = useAuth();
  const [open, setOpen] = useState(false);
  const [pwOpen, setPwOpen] = useState(false);
  const [pwDone, setPwDone] = useState(false);
  const [adminDlg, setAdminDlg] = useState<"reset" | "status" | null>(null);
  const box = useRef<HTMLDivElement>(null);

  // 點外面或按 Esc 關閉
  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => {
      if (box.current && !box.current.contains(e.target as Node)) setOpen(false);
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setOpen(false);
    };
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  if (!me) return null;
  const close = () => setOpen(false);
  const isAdmin = me.perm === "admin";

  return (
    <div className="um" ref={box}>
      <button type="button" className="um-btn" aria-haspopup="menu" aria-expanded={open} onClick={() => setOpen(!open)}>
        <Avatar name={me.name} color={me.avatar_color} size="sm" />
        <span className="um-name">{me.name}</span>
        <span className="um-caret" aria-hidden="true">
          ▾
        </span>
      </button>

      {open && (
        <div className="um-pop" role="menu">
          <div className="um-head">
            <a className="um-me" href={href("account")} onClick={close} aria-label="前往個人帳戶">
              <Avatar name={me.name} color={me.avatar_color} />
              <span className="um-me-t">
                <b>{me.name}</b>
                <span>{me.role_name || roleName(me.role)}</span>
                <span>{me.dept || roleDept(me.role)}</span>
              </span>
              <span className="um-go" aria-hidden="true">
                ›
              </span>
            </a>
          </div>
          <div className="um-menu">
            <a role="menuitem" href={href("account")} onClick={close}>
              個人帳戶
            </a>
            <button
              type="button"
              role="menuitem"
              onClick={() => {
                close();
                setPwDone(false);
                setPwOpen(true);
              }}
            >
              修改密碼
            </button>
          </div>
          {isAdmin && (
            <div className="um-menu">
              <a role="menuitem" href={href("admin_users")} onClick={close}>
                帳號管理
              </a>
              <a role="menuitem" href={href("retail")} onClick={close}>
                其他示範 › 流程 R
              </a>
            </div>
          )}
          {isAdmin && (
            <AdminMenuItems
              onPick={(w) => {
                close();
                setAdminDlg(w);
              }}
            />
          )}
          <div className="um-menu">
            {/* F-242：原本頁尾的「前往官方網站」移到這裡 */}
            <a role="menuitem" href="/" onClick={close}>
              前往官方網站
            </a>
          </div>
          <div className="um-menu">
            <button
              type="button"
              role="menuitem"
              onClick={() => {
                close();
                logout();
                navigate("login");
              }}
            >
              登出
            </button>
          </div>
        </div>
      )}

      <AdminDialogs open={adminDlg} onClose={() => setAdminDlg(null)} />

      {pwOpen && (
        <Modal title="修改密碼" onClose={() => setPwOpen(false)}>
          {pwDone ? (
            <div className="auth-stack">
              <p className="auth-ok">密碼已更新，下次登入請用新密碼。</p>
              <div className="auth-actions">
                <button type="button" className="auth-btn auth-btn-primary" onClick={() => setPwOpen(false)}>
                  關閉
                </button>
              </div>
            </div>
          ) : (
            <PasswordForm autoFocus onDone={() => setPwDone(true)} onCancel={() => setPwOpen(false)} />
          )}
        </Modal>
      )}
    </div>
  );
}
