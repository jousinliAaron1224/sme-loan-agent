// F-89 首頁：輪播海報（依角色，資料由 GET /api/home 用程式算）＋功能入口＋最新公告＋我的待辦
// 版面照法巴作品 js/home.js（海報輪播、白色橫條圖、最新情報、我的任務），顏色換成紅白。
import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { api } from "../api";
import { useAuth } from "../auth/AuthContext";
import type { HomeData, ModuleId, Poster, PosterBar } from "../auth/types";
import { href, navigate, type RouteName } from "../router";
import { IconAccount, IconAdmin, IconArrow, IconCredit, IconKb, IconLock, IconProposal, IconSearch, IconCompliance, IconMarketing, IconResearch, IconServiceQa } from "./Icons";
import { goLink, MODULE_NEED } from "./nav";

const AUTO_MS = 8000; // 8 秒自動換頁（工程預設）

/** F-96 依時段問候（瀏覽器時間：5–11 早安、11–18 午安、其他晚安） */
function greeting(d = new Date()): string {
  const h = d.getHours();
  return h >= 5 && h < 11 ? "早安" : h >= 11 && h < 18 ? "午安" : "晚安";
}

const FEATURES: { route: RouteName; module: ModuleId; label: string; icon: ReactNode; adminOnly?: boolean }[] = [
  { route: "wealth", module: "wealth", label: "財管建議書", icon: <IconProposal /> },
  { route: "credit", module: "credit", label: "授信報告", icon: <IconCredit /> },
  { route: "marketing", module: "marketing", label: "行銷企劃", icon: <IconMarketing /> },
  { route: "compliance", module: "compliance", label: "法遵檢核", icon: <IconCompliance /> },
  { route: "research", module: "research", label: "投研報告", icon: <IconResearch /> },
  { route: "service_qa", module: "service_qa", label: "客服品質", icon: <IconServiceQa /> },
  { route: "kb", module: "kb", label: "知識庫", icon: <IconKb /> },
  { route: "account", module: "account", label: "個人帳戶", icon: <IconAccount /> },
  { route: "admin_users", module: "admin", label: "帳號管理", icon: <IconAdmin />, adminOnly: true },
];

/** value 是 0 而且 display 不是數字（例如 system 海報的「LLM 供應商：mock」）→ 只顯示文字，不畫長度 0 的條 */
const isTextBar = (b: PosterBar) => b.value === 0 && Number.isNaN(Number(String(b.display).replace(/[\s,%]/g, "")));

function Bars({ bars }: { bars: PosterBar[] }) {
  const max = Math.max(...bars.filter((b) => !isTextBar(b)).map((b) => b.value), 1e-9);
  return (
    <div className="home-pbars">
      {bars.map((b, i) => isTextBar(b) ? (
        <div className="home-pbar-text" key={`${b.label}-${i}`}>{b.label}：{b.display}</div>
      ) : (
        <div className="home-pbar" key={`${b.label}-${i}`}>
          <span className="home-pbar-l" title={b.label}>{b.label}</span>
          <span className="home-pbar-t"><i style={{ width: `${Math.max(4, (b.value / max) * 100)}%` }} /></span>
          <span className="home-pbar-v">{b.display}</span>
        </div>
      ))}
    </div>
  );
}

function Carousel({ posters, hello }: { posters: Poster[]; hello: string }) {
  const [slide, setSlide] = useState(0);
  const [paused, setPaused] = useState(false);
  const n = posters.length;
  const go = useCallback((i: number) => setSlide(((i % n) + n) % n), [n]);
  const touchX = useRef<number | null>(null);

  useEffect(() => {
    if (n < 2 || paused) return;
    const t = window.setTimeout(() => go(slide + 1), AUTO_MS);
    return () => window.clearTimeout(t);
  }, [slide, paused, n, go]);

  return (
    <section className="home-hero" aria-roledescription="輪播" aria-label="今日重點"
      onMouseEnter={() => setPaused(true)} onMouseLeave={() => setPaused(false)}
      onFocus={() => setPaused(true)} onBlur={() => setPaused(false)}
      onKeyDown={(e) => { if (e.key === "ArrowLeft") go(slide - 1); if (e.key === "ArrowRight") go(slide + 1); }}
      onTouchStart={(e) => { touchX.current = e.touches[0].clientX; }}
      onTouchEnd={(e) => {
        if (touchX.current == null) return;
        const dx = e.changedTouches[0].clientX - touchX.current;
        touchX.current = null;
        if (Math.abs(dx) > 50) go(slide + (dx < 0 ? 1 : -1));
      }}>
      {hello && <div className="home-hello">{hello}</div>}
      <div className="home-track" style={{ transform: `translateX(-${slide * 100}%)` }}>
        {posters.map((p, i) => (
          <article key={p.key} className={`home-slide home-slide-${p.key}`} role="group" aria-roledescription="海報"
            aria-label={`${i + 1} / ${n}`} aria-hidden={i !== slide}>
            <div className="home-slide-in">
              <div className="home-slide-main">
                <div className="home-slide-kind">{p.kind}<span>・{p.date}</span></div>
                <h2 className="home-slide-t">{p.title}</h2>
                {p.desc && <p className="home-slide-d">{p.desc}</p>}
                <div className="home-slide-btns">
                  <button type="button" className="home-slide-go" tabIndex={i === slide ? 0 : -1} onClick={() => goLink(p.link)}>
                    前往處理
                  </button>
                </div>
              </div>
              <div className="home-slide-fig">
                <div className="home-slide-num">{p.num}<small>{p.unit}</small></div>
                <div className="home-slide-cap">{p.cap}</div>
                {p.bars.length > 0 && <Bars bars={p.bars.slice(0, 4)} />}
              </div>
            </div>
          </article>
        ))}
      </div>
      {n > 1 && (
        <>
          <button type="button" className="home-arr prev" aria-label="上一張" onClick={() => go(slide - 1)}><IconArrow dir="prev" /></button>
          <button type="button" className="home-arr next" aria-label="下一張" onClick={() => go(slide + 1)}><IconArrow dir="next" /></button>
          <div className="home-dots">
            {posters.map((p, i) => (
              <button key={p.key} type="button" aria-label={`第 ${i + 1} 張`} aria-current={i === slide ? "true" : undefined} onClick={() => go(i)} />
            ))}
          </div>
        </>
      )}
    </section>
  );
}

/** F-93 首頁搜尋框 → F-247：送出後到知識庫頁，把輸入的文字當第一個問題問知識庫助理（關鍵字膠囊已拿掉，F-241）。
 *  F-92 預設密碼提示條停用（F-241），不再顯示。 */
function HomeSearch() {
  const [q, setQ] = useState("");
  return (
    <section className="home-search" aria-label="問知識庫助理">
      <form className="home-search-box" onSubmit={(e) => { e.preventDefault(); const t = q.trim(); if (t) navigate("kb", { q: t }); }}>
        <IconSearch />
        <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="我想了解…（直接問知識庫助理）" aria-label="問知識庫助理" />
        <button type="submit">搜尋</button>
      </form>
    </section>
  );
}

export function HomePage() {
  const { me, can } = useAuth();
  const [data, setData] = useState<HomeData | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    api.home().then(setData).catch((e: Error) => setError(e.message));
  }, []);

  const name = data?.greeting_name || me?.name || "";
  const hello = name ? `${greeting()}，${name}` : "";
  const isAdmin = me?.role === "admin" || !!me?.modules.includes("admin");
  const features = FEATURES.filter((f) => !f.adminOnly || isAdmin);

  return (
    <div className="home">
      {data && data.posters.length > 0 ? (
        <Carousel posters={data.posters} hello={hello} />
      ) : (
        <section className="home-hero home-hero-empty">
          {hello && <div className="home-hello">{hello}</div>}
          <div className="home-slide-in">
            <div className="home-slide-main">
              <h2 className="home-slide-t">{error ? "首頁資料暫時無法載入" : data ? "目前沒有新的重點" : "載入中…"}</h2>
              {error && <p className="home-slide-d">{error}</p>}
            </div>
          </div>
        </section>
      )}

      <div className="home-wrap">
        <section className="home-features" aria-label="功能入口">
          {features.map((f) => {
            const ok = can(f.module);
            const need = `需要${MODULE_NEED[f.module]}角色`;
            return ok ? (
              <a key={f.route} className="home-feat" href={href(f.route)}>
                <span className="home-feat-icon">{f.icon}</span>
                <span className="home-feat-label">{f.label}</span>
              </a>
            ) : (
              <div key={f.route} className="home-feat home-feat-locked" aria-disabled="true" title={need} tabIndex={0}>
                <span className="home-feat-lock"><IconLock /></span>
                <span className="home-feat-icon">{f.icon}</span>
                <span className="home-feat-label">{f.label}</span>
                <span className="home-feat-tip" role="tooltip">{need}</span>
              </div>
            );
          })}
        </section>

        {can("kb") && <HomeSearch />}

        <div className="home-grid">
          <section className="home-card">
            <div className="home-card-h">
              <h2>最新公告</h2>
              {can("kb") && <a className="home-more" href={href("kb")}>看全部 →</a>}
            </div>
            {data ? (
              data.notices.length ? (
                <div className="home-nlist">
                  {data.notices.slice(0, 5).map((x) => (
                    <button type="button" key={x.doc_id} className="home-nrow" onClick={() => navigate("kb", { doc: x.doc_id })}>
                      <span className="home-nrow-d">{x.effective_date}</span>
                      <span className="home-nrow-t">{x.title}</span>
                    </button>
                  ))}
                </div>
              ) : (
                <div className="home-empty">目前沒有公告</div>
              )
            ) : (
              <div className="home-empty">{error ? "載入失敗" : "載入中…"}</div>
            )}
          </section>
          <section className="home-card">
            <div className="home-card-h">
              <h2>我的待辦</h2>
            </div>
            {data ? (
              data.todos.length ? (
                <ul className="home-inbox">
                  {data.todos.slice(0, 5).map((t, i) => (
                    <li key={`${t.link}-${i}`}>
                      <button type="button" className="home-inbox-t" onClick={() => goLink(t.link)}>{t.title}</button>
                      {t.sub && <div className="home-inbox-m">{t.sub}</div>}
                    </li>
                  ))}
                </ul>
              ) : (
                <div className="home-empty">目前沒有待辦</div>
              )
            ) : (
              <div className="home-empty">{error ? "載入失敗" : "載入中…"}</div>
            )}
          </section>
        </div>
      </div>
    </div>
  );
}
