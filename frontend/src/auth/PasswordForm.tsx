// 修改密碼表單（F-87）：個人帳戶頁的「修改密碼」卡片與使用者選單的對話框共用。
// 照法巴版 auth.js 的 R.pwDialog：三個欄位各有顯示／隱藏、強度條、規則即時打勾、兩次輸入是否一致。
import { useId, useState, type FormEvent } from "react";
import { api } from "../api";
import { useAuth } from "./AuthContext";
import { checkNewPassword, errMessage, PW_RULES, strength, STRENGTH_NAME } from "./rules";
import "./auth.css";

function PwInput({
  id,
  label,
  value,
  onChange,
  autoComplete,
  autoFocus,
  describedBy,
}: {
  id: string;
  label: string;
  value: string;
  onChange: (v: string) => void;
  autoComplete: string;
  autoFocus?: boolean;
  describedBy?: string;
}) {
  const [show, setShow] = useState(false);
  return (
    <div className="auth-field">
      <label htmlFor={id}>{label}</label>
      <div className="auth-pw-wrap">
        <input
          id={id}
          type={show ? "text" : "password"}
          value={value}
          autoComplete={autoComplete}
          autoFocus={autoFocus}
          aria-describedby={describedBy}
          onChange={(e) => onChange(e.target.value)}
        />
        <button
          type="button"
          className="auth-pw-eye"
          aria-pressed={show}
          aria-label={show ? "隱藏密碼" : "顯示密碼"}
          onClick={() => setShow(!show)}
        >
          {show ? "隱藏" : "顯示"}
        </button>
      </div>
    </div>
  );
}

export function PasswordForm({ onDone, onCancel, autoFocus }: { onDone?: () => void; onCancel?: () => void; autoFocus?: boolean }) {
  const { me, refresh } = useAuth();
  const uid = useId();
  const [oldPw, setOldPw] = useState("");
  const [newPw, setNewPw] = useState("");
  const [confirm, setConfirm] = useState("");
  const [err, setErr] = useState("");
  const [ok, setOk] = useState("");
  const [busy, setBusy] = useState(false);
  const s = strength(newPw);
  const edit = (set: (v: string) => void) => (v: string) => {
    set(v);
    setErr("");
    setOk("");
  };

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (busy) return;
    const bad = checkNewPassword(oldPw, newPw, confirm);
    if (bad) {
      setErr(bad);
      return;
    }
    setBusy(true);
    try {
      await api.changePassword(oldPw, newPw);
      setOldPw("");
      setNewPw("");
      setConfirm("");
      setOk("密碼已更新");
      await refresh();
      onDone?.();
    } catch (e2) {
      setErr(errMessage(e2));
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="auth-stack" onSubmit={submit} noValidate>
      {/* 給密碼管理員對應帳號用 */}
      <input type="text" autoComplete="username" value={me?.email ?? ""} hidden readOnly />
      <PwInput id={`${uid}-old`} label="目前密碼" value={oldPw} onChange={edit(setOldPw)} autoComplete="current-password" autoFocus={autoFocus} />
      <div>
        <PwInput id={`${uid}-new`} label="新密碼" value={newPw} onChange={edit(setNewPw)} autoComplete="new-password" describedBy={`${uid}-rules`} />
        <div className="auth-pw-meter" data-s={s} aria-hidden="true">
          <i />
          <i />
          <i />
        </div>
        {newPw && <span className="auth-small auth-muted">強度：{STRENGTH_NAME[s]}</span>}
        <ul className="auth-pw-rules" id={`${uid}-rules`}>
          {PW_RULES.map((r) => (
            <li key={r.id} className={newPw && r.ok(newPw) ? "ok" : ""}>
              {r.label}
            </li>
          ))}
          <li className={newPw && newPw !== oldPw ? "ok" : ""}>不能和目前密碼相同</li>
        </ul>
      </div>
      <div>
        <PwInput id={`${uid}-new2`} label="再輸入一次新密碼" value={confirm} onChange={edit(setConfirm)} autoComplete="new-password" />
        {confirm && (
          <span className={`auth-small ${confirm === newPw ? "auth-good" : "auth-bad"}`}>
            {confirm === newPw ? "✓ 兩次輸入一致" : "✗ 兩次輸入不一致"}
          </span>
        )}
      </div>
      <p className="auth-err" role="alert">
        {err}
      </p>
      {ok && <p className="auth-ok">{ok}</p>}
      <div className="auth-actions">
        {onCancel && (
          <button type="button" className="auth-btn auth-btn-secondary" onClick={onCancel}>
            取消
          </button>
        )}
        <button type="submit" className="auth-btn auth-btn-primary" disabled={busy}>
          {busy ? "儲存中…" : "儲存新密碼"}
        </button>
      </div>
    </form>
  );
}
