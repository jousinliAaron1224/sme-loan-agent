// F-87 個人帳戶頁（#/account）。介面約定：沒有 props。
// 照法巴版 js/account.js：頁首大頭像＋姓名＋角色・部門・職稱；基本資料表單（頭像顏色預覽跟著姓名變、還原、儲存）；
// 安全性（預設密碼提醒或上次修改時間）＋修改密碼；部門與權限唯讀。外觀／語言偏好、這台裝置不搬；多一張登入紀錄（README 14.3）。
import { useEffect, useState, type FormEvent } from "react";
import { api } from "../api";
import { useRoute } from "../router";
import { useAuth } from "./AuthContext";
import { Avatar } from "./Avatar";
import { PasswordForm } from "./PasswordForm";
import { AVATAR_COLORS, PERM_NAME, roleDept, roleName } from "./roles";
import { checkProfile, errMessage, fmtDateTime, initial, type ProfileInput } from "./rules";
import type { LoginRecord, Me } from "./types";
import "./auth.css";

function fromMe(me: Me): ProfileInput {
  return {
    name: me.name ?? "",
    title: me.title ?? "",
    contact_email: me.contact_email ?? "",
    ext: me.ext ?? "",
    avatar_color: AVATAR_COLORS.includes(me.avatar_color) ? me.avatar_color : AVATAR_COLORS[0],
  };
}

function ProfileCard({ me }: { me: Me }) {
  const { setMe } = useAuth();
  const [form, setForm] = useState<ProfileInput>(() => fromMe(me));
  const [err, setErr] = useState("");
  const [ok, setOk] = useState("");
  const [busy, setBusy] = useState(false);
  const set = (k: keyof ProfileInput) => (v: string) => {
    setForm((f) => ({ ...f, [k]: v }));
    setErr("");
    setOk("");
  };

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (busy) return;
    const bad = checkProfile(form);
    if (bad) {
      setErr(bad);
      return;
    }
    setBusy(true);
    try {
      const updated = await api.patchMe({
        name: form.name.trim(),
        title: form.title.trim(),
        contact_email: form.contact_email.trim(),
        ext: form.ext.trim(),
        avatar_color: form.avatar_color,
      });
      // 右上頭像與姓名跟著變；後端沒回 logins 等欄位時保留原本的
      setMe({ ...me, ...updated });
      setForm(fromMe({ ...me, ...updated }));
      setOk("個人資料已儲存");
    } catch (e2) {
      setErr(errMessage(e2));
    } finally {
      setBusy(false);
    }
  }

  const ch = initial(form.name);
  return (
    <section className="acct-card">
      <h2>個人資料</h2>
      <form className="auth-stack" onSubmit={submit} noValidate>
        <div className="auth-field">
          <span className="auth-label">頭像底色</span>
          <div className="acct-swatches" role="radiogroup" aria-label="頭像底色">
            {AVATAR_COLORS.map((c, i) => (
              <label key={c} className="acct-swatch">
                <input
                  type="radio"
                  name="acctColor"
                  value={c}
                  checked={form.avatar_color === c}
                  onChange={() => set("avatar_color")(c)}
                />
                <span aria-hidden="true" style={{ background: c }}>
                  {ch}
                </span>
                <span className="auth-sr">顏色 {i + 1}</span>
              </label>
            ))}
          </div>
        </div>
        <div className="acct-grid">
          <div className="auth-field">
            <label htmlFor="acName">
              姓名 <span className="auth-bad">*</span>
            </label>
            <input id="acName" type="text" maxLength={20} autoComplete="name" value={form.name} onChange={(e) => set("name")(e.target.value)} />
          </div>
          <div className="auth-field">
            <label htmlFor="acTitle">職稱</label>
            <input id="acTitle" type="text" maxLength={30} placeholder="例如：資深理財專員" value={form.title} onChange={(e) => set("title")(e.target.value)} />
          </div>
          <div className="auth-field">
            <label htmlFor="acEmail">聯絡 Email</label>
            <input
              id="acEmail"
              type="text"
              inputMode="email"
              autoComplete="email"
              placeholder="name@workbench.demo"
              value={form.contact_email}
              onChange={(e) => set("contact_email")(e.target.value)}
            />
          </div>
          <div className="auth-field">
            <label htmlFor="acExt">分機</label>
            <input id="acExt" type="text" inputMode="numeric" maxLength={6} placeholder="1234" value={form.ext} onChange={(e) => set("ext")(e.target.value)} />
          </div>
        </div>
        <table className="acct-kv">
          <tbody>
            <tr>
              <th scope="row">登入 Email</th>
              <td>{me.email}</td>
            </tr>
            <tr>
              <th scope="row">角色</th>
              <td>{me.role_name || roleName(me.role)}</td>
            </tr>
            <tr>
              <th scope="row">部門</th>
              <td>{me.dept || roleDept(me.role)}</td>
            </tr>
            <tr>
              <th scope="row">權限</th>
              <td>{PERM_NAME[me.perm] ?? me.perm}</td>
            </tr>
          </tbody>
        </table>
        <p className="auth-note">角色、部門與權限由管理員在「帳號管理」設定。</p>
        <p className="auth-err" role="alert">
          {err}
        </p>
        {ok && <p className="auth-ok">{ok}</p>}
        <div className="auth-actions">
          <button
            type="button"
            className="auth-btn auth-btn-secondary"
            onClick={() => {
              setForm(fromMe(me));
              setErr("");
              setOk("");
            }}
          >
            還原
          </button>
          <button type="submit" className="auth-btn auth-btn-primary" disabled={busy}>
            {busy ? "儲存中…" : "儲存"}
          </button>
        </div>
      </form>
    </section>
  );
}

function PasswordCard({ me }: { me: Me }) {
  return (
    <section className="acct-card" id="acct-password">
      <h2>修改密碼</h2>
      {me.pw_changed_at ? (
        <p className="auth-muted">
          上次修改：<b>{fmtDateTime(me.pw_changed_at)}</b>
        </p>
      ) : (
        <div className="acct-callout">你還在使用預設密碼，建議盡快修改。</div>
      )}
      <PasswordForm />
    </section>
  );
}

function LoginsCard({ me }: { me: Me }) {
  const [rows, setRows] = useState<LoginRecord[]>(me.logins ?? []);
  const [err, setErr] = useState("");
  useEffect(() => {
    let alive = true;
    api
      .myLogins()
      .then((l) => alive && setRows(l))
      .catch((e) => alive && setErr(errMessage(e)));
    return () => {
      alive = false;
    };
  }, [me.user_id]);
  return (
    <section className="acct-card">
      <h2>登入紀錄</h2>
      <p className="auth-muted">最近 10 次登入的時間與裝置。看到不認得的紀錄，請立刻修改密碼並通知管理員。</p>
      {err && <p className="auth-err">{err}</p>}
      {rows.length === 0 ? (
        <p className="auth-muted">還沒有登入紀錄。</p>
      ) : (
        <table className="auth-table">
          <thead>
            <tr>
              <th>時間</th>
              <th>裝置</th>
            </tr>
          </thead>
          <tbody>
            {rows.slice(0, 10).map((r, i) => (
              <tr key={`${r.ts}-${i}`}>
                <td className="auth-tnum">
                  {fmtDateTime(r.ts)}
                  {i === 0 && <span className="auth-tag">這次</span>}
                </td>
                <td>{r.device || "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}

export function AccountPage() {
  const { me } = useAuth();
  const route = useRoute();
  // #/account?section=password：捲到修改密碼卡片
  useEffect(() => {
    if (route.params.section === "password") document.getElementById("acct-password")?.scrollIntoView({ behavior: "smooth", block: "start" });
  }, [route.params.section]);
  if (!me) return null;
  const sub = [me.role_name || roleName(me.role), me.dept || roleDept(me.role), me.title].filter(Boolean).join("・");
  return (
    <div className="acct-page">
      <header className="acct-head">
        <Avatar name={me.name} color={me.avatar_color} size="lg" />
        <div>
          <h1>{me.name}</h1>
          <p>{sub}</p>
        </div>
      </header>
      <ProfileCard key={me.user_id} me={me} />
      <PasswordCard me={me} />
      <LoginsCard me={me} />
    </div>
  );
}
