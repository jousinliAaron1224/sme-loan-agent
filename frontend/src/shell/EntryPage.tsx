// F-210 入口頁（#/，未登入時預設）：「我是客戶」→ 客戶端、「行員登入」→ 登入頁。紅白風格沿用 F-80。
import { LogoLockup } from "../auth/Logo";
import { href } from "../router";

export function EntryPage() {
  return (
    <div className="entry">
      <header className="entry-head">
        <LogoLockup />
      </header>
      <main className="entry-main">
        <h1>AI 幫你把銀行的事辦完，關鍵決定由人做</h1>
        <p className="entry-sub">數字由程式算、文字由 AI 寫、合規由規則查、決定由人做。</p>
        <div className="entry-cards">
          <a className="entry-door entry-door-main" href={href("customer")}>
            <span className="entry-door-k">我是客戶</span>
            <span className="entry-door-t">個人・企業</span>
            <span className="entry-door-d">問方案、備文件、送申請，每一步看得到進度</span>
            <span className="entry-door-go">進入客戶端 →</span>
          </a>
          <a className="entry-door" href={href("login")}>
            <span className="entry-door-k">行員登入</span>
            <span className="entry-door-t">金融 AI 工作台</span>
            <span className="entry-door-d">理專、企金、法遵、行銷、投研、客服的 AI 工作台</span>
            <span className="entry-door-go">行員登入 →</span>
          </a>
        </div>
      </main>
      <footer className="entry-foot">示範系統，資料皆為虛構</footer>
    </div>
  );
}
