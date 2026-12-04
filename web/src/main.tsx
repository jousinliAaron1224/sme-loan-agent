import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { App } from "./App";
import { ErrorBoundary } from "./site/ErrorBoundary";
import { applyLegacyRedirect } from "./router";
import "./brand/brand.css";
import "./site/site.css";
import "./other/other.css";

// F-228：先處理舊網址（後台 hash → /staff/；#/customer → #/business），轉去後台就不渲染
if (!applyLegacyRedirect()) {
  createRoot(document.getElementById("root")!).render(
    <StrictMode>
      <ErrorBoundary>
        <App />
      </ErrorBoundary>
    </StrictMode>,
  );
}
