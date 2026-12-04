// 官網錯誤邊界（F-357，比照後台 F-324）：任何一頁丟錯都不能整個畫面變白。
// 畫面只顯示「這個頁面暫時無法顯示」＋「回首頁」「重新載入」，技術訊息只寫進 console；換頁（hash 改變）時自動清掉錯誤。
import { Component, type ErrorInfo, type ReactNode } from "react";

export class ErrorBoundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false };

  static getDerivedStateFromError(): { failed: boolean } {
    return { failed: true };
  }

  componentDidCatch(error: Error, info: ErrorInfo): void {
    console.error("[ErrorBoundary]", error, info.componentStack);
  }

  componentDidMount(): void {
    window.addEventListener("hashchange", this.reset);
  }

  componentWillUnmount(): void {
    window.removeEventListener("hashchange", this.reset);
  }

  reset = (): void => {
    if (this.state.failed) this.setState({ failed: false });
  };

  render(): ReactNode {
    if (!this.state.failed) return this.props.children;
    return (
      <div className="site-error" role="alert">
        <p>這個頁面暫時無法顯示</p>
        <div className="site-error-btns">
          <a href="#/" onClick={this.reset}>回首頁</a>
          <button type="button" onClick={() => window.location.reload()}>重新載入</button>
        </div>
      </div>
    );
  }
}
