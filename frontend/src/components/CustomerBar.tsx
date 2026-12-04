import type { ReactNode } from "react";
import type { CustomerDetail, CustomerSummary, Health } from "../types";

// 模組頁的副標列（F-90）：模組名／視角、示範客戶切換與帳戶餘額（流程 R）、目前用哪個模型、重置（F-08）、
// 管理員的「檢視身分」。流程與身分下拉已拿掉：流程交給導覽列，身分交給登入（README 14.6）。

interface Props {
  customers: CustomerSummary[];
  customerId: string;
  detail: CustomerDetail | null;
  health: Health | null;
  busy: boolean;
  onSwitch: (id: string) => void;
  onReset: () => void;
  workflowId: string;
  /** 副標列左邊的標題（例如「財管建議書 ／ 理專工作台」） */
  title?: ReactNode;
  role?: "advisor" | "supervisor";
  /** 有給（管理員）才顯示「檢視身分」下拉 */
  onRole?: (role: "advisor" | "supervisor") => void;
}

export function CustomerBar({ customers, customerId, detail, health, busy, onSwitch, onReset, workflowId, title, role = "advisor", onRole }: Props) {
  const wealth = workflowId === "wealth_proposal";
  const credit = workflowId === "credit_memo";
  return (
    <header className="topbar shell-subbar">
      {title && <div className="shell-subbar-title">{title}</div>}
      {!(wealth || credit) && (
      <>
      <label className="picker">
        示範客戶
        <select value={customerId} disabled={busy} onChange={(e) => onSwitch(e.target.value)}>
          <optgroup label="個人">
            {customers.filter((c) => c.type === "individual").map((c) => (
              <option key={c.customer_id} value={c.customer_id}>
                {c.customer_id} {c.name}・{c.subtitle}
              </option>
            ))}
          </optgroup>
          <optgroup label="中小企業">
            {customers.filter((c) => c.type === "business").map((c) => (
              <option key={c.customer_id} value={c.customer_id}>
                {c.customer_id} {c.name}・{c.subtitle}
              </option>
            ))}
          </optgroup>
        </select>
      </label>
      <div className="accounts">
        {detail?.accounts.map((a) => (
          <span key={a.account_id} className="account-chip" title={a.account_number}>
            {a.type} NT${a.balance.toLocaleString()}
          </span>
        ))}
      </div>
      </>
      )}
      <div className="provider" title={health?.llm_error ?? ""}>
        LLM：{health ? `${health.llm_provider}${health.model ? ` (${health.model})` : ""}` : "…"}
        {health?.llm_error && <span className="badge badge-err">設定錯誤</span>}
      </div>
      <button className="btn-reset" disabled={busy} onClick={onReset}>
        重置 Demo
      </button>
      {(wealth || credit) && onRole && (
        <label className="picker shell-view-picker">
          檢視身分
          <select value={role} disabled={busy} onChange={(e) => onRole(e.target.value as "advisor" | "supervisor")}>
            <option value="advisor">{credit ? "RM：陳經理（虛構）" : "理專：周理專（虛構）"}</option>
            <option value="supervisor">{credit ? "審查部：林襄理（虛構）" : "主管：林主管（虛構）"}</option>
          </select>
        </label>
      )}
    </header>
  );
}
