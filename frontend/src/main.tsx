import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import App from "./App";
import { AuthProvider } from "./auth/AuthContext";
import { ErrorBoundary } from "./shell/ErrorBoundary";
import "./shell/shell.css";
import "./styles.css";

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    {/* F-324：最外層再包一層，外框本身出錯也不是白畫面 */}
    <ErrorBoundary>
      <AuthProvider>
        <App />
      </AuthProvider>
    </ErrorBoundary>
  </StrictMode>,
);
