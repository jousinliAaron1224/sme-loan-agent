import type { CloudStatus, Health } from "../types";

// F-35 AWS 狀態列：每個服務一個小燈（綠＝AWS 即時、灰＝示範模式、紅＝錯誤），可按重新檢查。
const LLM_LABELS: Record<string, string> = { bedrock: "Bedrock · Claude", anthropic: "Claude（Anthropic API）", mock: "模型" };

export function CloudStatusBar({ status, health, busy, onRefresh }: {
  status: CloudStatus | null;
  health: Health | null;
  busy: boolean;
  onRefresh: () => void;
}) {
  const llmLight = !health ? "gray" : health.llm_error ? "red" : health.llm_provider === "mock" ? "gray" : "green";
  return (
    <div className="cloud-bar">
      <span className="cloud-title">服務狀態</span>
      <span className={`cloud-item light-${llmLight}`} title={health?.llm_error ?? health?.model ?? ""}>
        <i className="light" />
        {LLM_LABELS[health?.llm_provider ?? "mock"] ?? health?.llm_provider}
        {health?.llm_provider === "mock" && <small>示範</small>}
      </span>
      {(status?.services ?? []).map((s) => (
        <span key={s.service} className={`cloud-item light-${s.light}`} title={`${s.state_label}：${s.message}`}>
          <i className="light" />
          {s.label}
          {s.mode === "mock" ? <small>示範</small> : s.light === "red" ? <small>{s.state_label}</small> : null}
        </span>
      ))}
      <span className="cloud-mode muted">
        {status ? (status.mode === "aws" ? `AWS ${status.region}` : "CLOUD_MODE=mock（離線示範）") : "讀取中…"}
      </span>
      <button className="link-button inline" disabled={busy} onClick={onRefresh}>重新檢查</button>
    </div>
  );
}
