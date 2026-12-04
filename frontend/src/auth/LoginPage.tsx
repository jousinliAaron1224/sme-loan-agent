// F-86 登入頁（README 14.4）。介面約定：沒有 props；登入成功後導到 ?next= 指的頁（或被踢回登入前的那頁），否則 #/home。
// 行為照法巴版 auth.js 的 renderLogin 逐行改寫：記住上次的 Email、顯示／隱藏密碼、錯誤訊息在按鈕上方、
// 被鎖定時倒數（存在 localStorage，重新整理也接著倒數）、錯誤後選取密碼欄。本機模式、語言切換不搬。
import { useEffect, useRef, useState, type FormEvent } from "react";
import { ApiError } from "../api";
import { navigate, useRoute } from "../router";
import { useAuth } from "./AuthContext";
import { Logo } from "./Logo";
import { DEMO_ACCOUNTS, DEMO_PASSWORD, ROLES } from "./roles";
import { errMessage } from "./rules";
import "./auth.css";

const LAST_KEY = "workbench.login.last"; // 上次登入的 Email
const LOCK_KEY = "workbench.login.lock"; // 鎖定到什麼時候（毫秒）

function readLock(): number {
  const v = Number(localStorage.getItem(LOCK_KEY) || 0);
  return v > Date.now() ? v : 0;
}

/** 登入後要去的 hash：?next=/wealth?customer=W002；不在登入路由時（外框直接顯示登入頁）就回原本這頁 */
function nextHash(route: ReturnType<typeof useRoute>): string {
  const raw = route.name === "login" ? route.params.next ?? "" : route.raw;
  if (raw.startsWith("/") && !raw.startsWith("/login")) return `#${raw}`;
  return "";
}

export function LoginPage() {
  const { login, expiredMessage } = useAuth();
  const route = useRoute();
  const [email, setEmail] = useState(() => localStorage.getItem(LAST_KEY) ?? "");
  const [pw, setPw] = useState("");
  const [show, setShow] = useState(false);
  const [remember, setRemember] = useState(true);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const [lockUntil, setLockUntil] = useState(readLock);
  const [now, setNow] = useState(() => Date.now());
  const emailRef = useRef<HTMLInputElement>(null);
  const pwRef = useRef<HTMLInputElement>(null);
  const btnRef = useRef<HTMLButtonElement>(null);

  const left = lockUntil ? Math.ceil((lockUntil - now) / 1000) : 0;
  const locked = left > 0;

  // 鎖定倒數
  useEffect(() => {
    if (!lockUntil) return;
    const tick = () => {
      const t = Date.now();
      setNow(t);
      if (t >= lockUntil) {
        localStorage.removeItem(LOCK_KEY);
        setLockUntil(0);
      }
    };
    tick();
    const id = window.setInterval(tick, 1000);
    return () => window.clearInterval(id);
  }, [lockUntil]);

  // 有記住的 Email 就直接停在密碼欄
  useEffect(() => {
    (email ? pwRef : emailRef).current?.focus();
    // 只在第一次顯示時決定游標位置
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (busy || locked) return;
    if (!email.trim()) {
      setErr("請輸入 Email。");
      emailRef.current?.focus();
      return;
    }
    if (!pw) {
      setErr("請輸入密碼。");
      pwRef.current?.focus();
      return;
    }
    setBusy(true);
    setErr("");
    try {
      await login(email.trim(), pw, remember);
      localStorage.removeItem(LOCK_KEY);
      localStorage.setItem(LAST_KEY, email.trim());
      const next = nextHash(route);
      if (next) window.location.hash = next;
      else navigate("home");
    } catch (e2) {
      setBusy(false);
      pwRef.current?.select();
      if (e2 instanceof ApiError && (e2.status === 429 || e2.code === "locked")) {
        const until = Date.now() + (e2.retryAfter || 30) * 1000;
        localStorage.setItem(LOCK_KEY, String(until));
        setLockUntil(until);
      } else {
        setErr(errMessage(e2));
      }
    }
  }

  function pickDemo(demoEmail: string) {
    setEmail(demoEmail);
    setPw(DEMO_PASSWORD);
    setErr("");
    // 帶入後游標停在「登入」，不自動送出
    window.setTimeout(() => btnRef.current?.focus(), 0);
  }

  const message = locked ? `密碼錯誤次數過多，請 ${left} 秒後再試。` : err;

  return (
    <div className="auth-login">
      <section className="auth-login-brand">
        <div className="auth-login-brand-in">
          <div className="auth-login-logo">
            <Logo size={56} variant="inverse" />
            <div>
              <b>金融 AI 工作台</b>
              <span>AI WORKBENCH FOR BANKING</span>
            </div>
          </div>
          <p className="auth-login-motto">
            數字由程式算、文字由 AI 寫、
            <br />
            合規由規則查、決定由人做。
          </p>
          <div className="auth-login-foot">
            <p>銀行內部系統・僅限授權行員使用</p>
            <p>示範系統，所有資料皆為虛構</p>
          </div>
        </div>
      </section>

      <section className="auth-login-side">
        <div className="auth-login-card">
          <h1>登入</h1>
          {expiredMessage && !message && <p className="auth-notice">{expiredMessage}</p>}
          <form className="auth-stack" onSubmit={submit} noValidate>
            <div className="auth-field">
              <label htmlFor="lgEmail">Email</label>
              <input
                ref={emailRef}
                id="lgEmail"
                type="email"
                inputMode="email"
                autoComplete="username"
                placeholder="name@workbench.demo"
                value={email}
                onChange={(e) => {
                  setEmail(e.target.value);
                  if (!locked) setErr("");
                }}
              />
            </div>
            <div className="auth-field">
              <label htmlFor="lgPw">密碼</label>
              <div className="auth-pw-wrap">
                <input
                  ref={pwRef}
                  id="lgPw"
                  type={show ? "text" : "password"}
                  autoComplete="current-password"
                  value={pw}
                  onChange={(e) => {
                    setPw(e.target.value);
                    if (!locked) setErr("");
                  }}
                />
                <button
                  type="button"
                  className="auth-pw-eye"
                  aria-pressed={show}
                  aria-label={show ? "隱藏密碼" : "顯示密碼"}
                  onClick={() => {
                    setShow(!show);
                    pwRef.current?.focus();
                  }}
                >
                  {show ? "隱藏" : "顯示"}
                </button>
              </div>
            </div>
            <label className="auth-check">
              <input type="checkbox" checked={remember} onChange={(e) => setRemember(e.target.checked)} /> 記住我（7 天）
            </label>
            <p className="auth-err" role="alert">
              {message}
            </p>
            <button ref={btnRef} type="submit" className="auth-btn auth-btn-primary auth-btn-block" disabled={busy || locked}>
              {busy ? "登入中…" : "登入"}
            </button>
          </form>

          <div className="auth-demo">
            <span className="auth-demo-label">示範帳號：</span>
            <div className="auth-demo-list">
              {DEMO_ACCOUNTS.map((d) => (
                <button key={d.email} type="button" className="auth-chip" title={d.email} onClick={() => pickDemo(d.email)}>
                  {ROLES[d.role].short}
                </button>
              ))}
            </div>
          </div>
          <p className="auth-note">忘記密碼請聯絡管理員，在「帳號管理」重設為預設密碼。</p>
          <p className="auth-note"><a href="/">← 回官方網站</a></p>
        </div>
      </section>
    </div>
  );
}
