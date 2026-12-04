// F-88 帳號管理頁（#/admin/users，只給管理員）。介面約定：沒有 props。
// 照法巴版 views-system.js「使用者與權限」分頁：每列頭像＋姓名（你）＋職稱、角色下拉、權限下拉、上次登入、密碼（預設／已自訂＋重設）。
// 改了就存、錯誤（例如 409「至少要保留一位管理員。」）直接顯示並重新載入；重設密碼加確認對話框（README 14.3）。
// P1（F-95）：分頁「操作紀錄」列出帳號稽核。
import { useCallback, useEffect, useState } from "react";
import { api } from "../api";
import { useAuth } from "./AuthContext";
import { Avatar } from "./Avatar";
import { Modal } from "./Modal";
import { DEMO_PASSWORD, PERM_NAME, PERM_ORDER, ROLE_ORDER, ROLES, roleName } from "./roles";
import { errMessage, fmtDateTime } from "./rules";
import type { AdminUserRow, AuthAuditEntry, Perm, Role } from "./types";
import "./auth.css";

const ACTION_NAME: Record<string, string> = {
  set_role: "改角色",
  role: "改角色",
  set_perm: "改權限",
  perm: "改權限",
  set_name: "改姓名",
  name: "改姓名",
  reset_password: "重設密碼",
  update_user: "修改帳號",
};

/** 稽核的前後值：{role: "rm"} → 「角色：企金 RM」 */
function showValue(v: unknown): string {
  if (v === null || v === undefined || v === "") return "—";
  if (typeof v !== "object") return String(v);
  return Object.entries(v as Record<string, unknown>)
    .map(([k, x]) => {
      if (k === "role") return `角色：${roleName(String(x))}`;
      if (k === "perm") return `權限：${PERM_NAME[x as Perm] ?? String(x)}`;
      if (k === "name") return `姓名：${String(x)}`;
      if (k === "pw_changed_at") return x ? "已自訂密碼" : "預設密碼";
      return `${k}：${typeof x === "object" ? JSON.stringify(x) : String(x)}`;
    })
    .join("、");
}

function UsersTab() {
  const { me, refresh } = useAuth();
  const [rows, setRows] = useState<AdminUserRow[] | null>(null);
  const [err, setErr] = useState("");
  const [msg, setMsg] = useState("");
  const [busyId, setBusyId] = useState("");
  const [resetTarget, setResetTarget] = useState<AdminUserRow | null>(null);

  const load = useCallback(async () => {
    try {
      setRows(await api.adminUsers());
    } catch (e) {
      setErr(errMessage(e));
    }
  }, []);
  useEffect(() => {
    load();
  }, [load]);

  const replace = (u: AdminUserRow) => setRows((rs) => (rs ? rs.map((r) => (r.user_id === u.user_id ? { ...r, ...u } : r)) : rs));

  async function patch(row: AdminUserRow, p: { role?: Role; perm?: Perm }, done: string) {
    setErr("");
    setMsg("");
    setBusyId(row.user_id);
    try {
      replace(await api.adminPatchUser(row.user_id, p));
      setMsg(done);
      if (row.user_id === me?.user_id) await refresh(); // 改到自己：右上選單與可用模組跟著變
    } catch (e) {
      setErr(errMessage(e));
      await load(); // 下拉回到伺服器上的值
    } finally {
      setBusyId("");
    }
  }

  async function doReset(row: AdminUserRow) {
    setResetTarget(null);
    setErr("");
    setMsg("");
    setBusyId(row.user_id);
    try {
      replace(await api.adminResetPassword(row.user_id));
      setMsg(`已將 ${row.name} 的密碼重設為預設密碼`);
      if (row.user_id === me?.user_id) await refresh();
    } catch (e) {
      setErr(errMessage(e));
    } finally {
      setBusyId("");
    }
  }

  if (!rows) return err ? <p className="auth-err">{err}</p> : <p className="auth-muted">載入中…</p>;

  return (
    <>
      {err && (
        <p className="adm-banner adm-banner-err" role="alert">
          {err}
        </p>
      )}
      {msg && <p className="adm-banner adm-banner-ok">{msg}</p>}
      <div className="adm-table-wrap">
        <table className="auth-table adm-table">
          <thead>
            <tr>
              <th>姓名</th>
              <th>Email</th>
              <th>角色</th>
              <th>權限</th>
              <th>上次登入</th>
              <th>密碼</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => {
              const busy = busyId === r.user_id;
              return (
                <tr key={r.user_id}>
                  <td>
                    <div className="adm-user">
                      <Avatar name={r.name} color={r.avatar_color} size="sm" />
                      <div>
                        <div>
                          {r.name}
                          {r.user_id === me?.user_id && <span className="auth-muted">（你）</span>}
                        </div>
                        {r.title && <div className="auth-small auth-muted">{r.title}</div>}
                      </div>
                    </div>
                  </td>
                  <td className="auth-small">{r.email}</td>
                  <td>
                    <select
                      className="adm-select"
                      aria-label={`${r.name} 的角色`}
                      value={r.role}
                      disabled={busy}
                      onChange={(e) => {
                        const role = e.target.value as Role;
                        patch(r, { role }, `已將 ${r.name} 的角色改為「${roleName(role)}」`);
                      }}
                    >
                      {ROLE_ORDER.map((k) => (
                        <option key={k} value={k}>
                          {ROLES[k].name}（{ROLES[k].dept}）
                        </option>
                      ))}
                    </select>
                  </td>
                  <td>
                    <select
                      className="adm-select"
                      aria-label={`${r.name} 的權限`}
                      value={r.perm}
                      disabled={busy}
                      onChange={(e) => {
                        const perm = e.target.value as Perm;
                        patch(r, { perm }, `已將 ${r.name} 的權限改為「${PERM_NAME[perm]}」`);
                      }}
                    >
                      {PERM_ORDER.map((p) => (
                        <option key={p} value={p}>
                          {PERM_NAME[p]}
                        </option>
                      ))}
                    </select>
                  </td>
                  <td className="auth-small auth-tnum">{r.last_login ? fmtDateTime(r.last_login) : <span className="auth-muted">尚未登入</span>}</td>
                  <td className="adm-pw">
                    <span className={r.default_password ? "adm-pill adm-pill-warn" : "adm-pill"}>{r.default_password ? "預設密碼" : "已自訂"}</span>
                    <button type="button" className="auth-btn auth-btn-secondary auth-btn-sm" disabled={busy} onClick={() => setResetTarget(r)}>
                      重設
                    </button>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <p className="auth-note">
        角色決定登入後能用哪些模組與首頁內容。忘記密碼時可在這裡重設為預設密碼，本人登入後可從右上角自行修改。至少要保留一位管理員。
      </p>

      {resetTarget && (
        <Modal title="重設密碼" onClose={() => setResetTarget(null)}>
          <div className="auth-stack">
            <p>
              確定要把 <b>{resetTarget.name}</b>（{resetTarget.email}）的密碼重設為預設密碼嗎？
            </p>
            <p className="auth-muted">重設後對方要用預設密碼「{DEMO_PASSWORD}」登入，登入後請自行修改。這個動作會寫進操作紀錄。</p>
            <div className="auth-actions">
              <button type="button" className="auth-btn auth-btn-secondary" onClick={() => setResetTarget(null)}>
                取消
              </button>
              <button type="button" className="auth-btn auth-btn-primary" autoFocus onClick={() => doReset(resetTarget)}>
                確定重設
              </button>
            </div>
          </div>
        </Modal>
      )}
    </>
  );
}

function AuditTab() {
  const [rows, setRows] = useState<AuthAuditEntry[] | null>(null);
  const [names, setNames] = useState<Record<string, string>>({});
  const [err, setErr] = useState("");
  useEffect(() => {
    api
      .adminAudit()
      .then((l) => setRows([...l].sort((a, b) => String(b.ts).localeCompare(String(a.ts)))))
      .catch((e) => setErr(errMessage(e)));
    api
      .users()
      .then((us) => setNames(Object.fromEntries(us.map((u) => [u.user_id, u.name]))))
      .catch(() => {});
  }, []);
  if (err) return <p className="auth-err">{err}</p>;
  if (!rows) return <p className="auth-muted">載入中…</p>;
  if (rows.length === 0) return <p className="auth-muted">還沒有帳號相關的操作紀錄。</p>;
  return (
    <div className="adm-table-wrap">
      <table className="auth-table adm-table">
        <thead>
          <tr>
            <th>時間</th>
            <th>操作者</th>
            <th>動作</th>
            <th>對象</th>
            <th>修改前</th>
            <th>修改後</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((a, i) => (
            <tr key={`${a.ts}-${i}`}>
              <td className="auth-small auth-tnum">{fmtDateTime(a.ts)}</td>
              <td>{a.actor_name || names[a.actor] || a.actor}</td>
              <td>{ACTION_NAME[a.action] ?? a.action}</td>
              <td>{names[a.target] ?? a.target}</td>
              <td className="auth-small">{showValue(a.before)}</td>
              <td className="auth-small">{showValue(a.after)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="auth-note">操作紀錄只增不改，新的在上面。</p>
    </div>
  );
}

export function AdminUsersPage() {
  const { me } = useAuth();
  const [tab, setTab] = useState<"users" | "audit">("users");
  if (!me) return null;
  if (me.perm !== "admin") {
    return (
      <div className="adm-page">
        <p className="adm-banner adm-banner-err">這個操作需要「管理員」權限。</p>
      </div>
    );
  }
  return (
    <div className="adm-page">
      <header className="adm-head">
        <h1>帳號管理</h1>
        <p className="auth-muted">管理行員帳號的角色、權限與密碼。</p>
      </header>
      <div className="adm-tabs" role="tablist">
        <button type="button" role="tab" aria-selected={tab === "users"} className={tab === "users" ? "on" : ""} onClick={() => setTab("users")}>
          帳號列表
        </button>
        <button type="button" role="tab" aria-selected={tab === "audit"} className={tab === "audit" ? "on" : ""} onClick={() => setTab("audit")}>
          操作紀錄
        </button>
      </div>
      <section className="acct-card adm-card">{tab === "users" ? <UsersTab /> : <AuditTab />}</section>
    </div>
  );
}
