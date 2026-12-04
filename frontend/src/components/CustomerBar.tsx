import type { ReactNode } from "react";
import { displayName, displayText } from "../lib/displayText";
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

export function CustomerBar({ customers, customerId, detail, health, busy, onSwitch, onReset, workflowId, title }: Props) {
  const wealth = workflowId === "wealth_proposal";
  const credit = workflowId === "credit_memo";
  return (
    <header className="topbar shell-subbar">
      {title && <div className="shell-subbar-title">{title}</div>}
      {!(wealth || credit) && (
      <>
      <label className="picker">
        客戶
        <select value={customerId} disabled={busy} onChange={(e) => onSwitch(e.target.value)}>
          <optgroup label="個人">
            {customers.filter((c) => c.type === "individual").map((c) => (
              <option key={c.customer_id} value={c.customer_id}>
                {c.customer_id} {displayName(c.name)}・{displayText(c.subtitle)}
              </option>
            ))}
          </optgroup>
          <optgroup label="中小企業">
            {customers.filter((c) => c.type === "business").map((c) => (
              <option key={c.customer_id} value={c.customer_id}>
                {c.customer_id} {displayName(c.name)}・{displayText(c.subtitle)}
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
      {/* F-280／F-281：「LLM：…」「重置 Demo」「檢視身分」只留在流程 R 示範頁；財管、授信改到管理員的使用者選單 */}
      {!(wealth || credit) && (
        <>
          {/* F-362：「LLM：…」模型名稱拿掉（系統內部資訊，只在管理員「系統狀態」看）；設定錯誤照樣提示 */}
          {health?.llm_error && (
            <div className="provider" title={health.llm_error}>
              <span className="badge badge-err">設定錯誤</span>
            </div>
          )}
          <button className="btn-reset" disabled={busy} onClick={onReset}>
            重置 Demo
          </button>
        </>
      )}
    </header>
  );
}
