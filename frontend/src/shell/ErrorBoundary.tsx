// F-324 錯誤邊界（README 21.12）：任何一頁丟錯都不能整個 App 卸載變白畫面。
// 畫面只顯示「這個頁面暫時無法顯示」＋「回首頁」「重新載入」，技術訊息只寫進 console（鐵律 34）。
// resetKey 改變（換頁、換人、換檢視身分）時自動清掉錯誤，重新顯示內容。
import { Component, type ErrorInfo, type ReactNode } from "react";
import { href } from "../router";

export class ErrorBoundary extends Component<{ resetKey?: string; children: ReactNode }, { failed: boolean }> {
  state = { failed: false };

  static getDerivedStateFromError(): { failed: boolean } {
    return { failed: true };
  }

  componentDidCatch(error: Error, info: ErrorInfo): void {
    console.error("[ErrorBoundary]", error, info.componentStack);
  }

  componentDidUpdate(prev: { resetKey?: string }): void {
    if (this.state.failed && prev.resetKey !== this.props.resetKey) this.setState({ failed: false });
  }

  render(): ReactNode {
    if (!this.state.failed) return this.props.children;
    return (
      <div className="shell-error" role="alert">
        <svg viewBox="0 0 48 48" width="56" height="56" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
          <rect x="7" y="9" width="34" height="30" rx="4" />
          <path d="M7 17h34" />
          <path d="M24 23v7" />
          <circle cx="24" cy="34" r="0.6" fill="currentColor" />
        </svg>
        <p>這個頁面暫時無法顯示</p>
        <div className="shell-error-btns">
          <a className="shell-error-home" href={href("home")} onClick={() => this.setState({ failed: false })}>
            回首頁
          </a>
          <button type="button" onClick={() => window.location.reload()}>
            重新載入
          </button>
        </div>
      </div>
    );
  }
}

/** T-HN-207 用：只在測試時掛載（開發建置，或瀏覽器 sessionStorage 有 wb_crash_test=1 再加網址 ?crash_test=1），故意丟錯 */
export const crashTestOn = (params: Record<string, string>): boolean =>
  params.crash_test === "1" && (import.meta.env.DEV || window.sessionStorage.getItem("wb_crash_test") === "1");

export function CrashTest(): ReactNode {
  throw new Error("crash_test：測試錯誤邊界用的故意錯誤");
}
