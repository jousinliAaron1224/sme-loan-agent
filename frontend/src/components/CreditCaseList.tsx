import type { CreditCase } from "../types";

// 流程 A 左側：RM 的授信案件清單（F-50）。案號、借戶、申請金額、用途、狀態、疑點數。

const money = (n: number) => `${(n / 10000).toLocaleString("zh-TW")} 萬`;

export function CreditCaseList({ cases, selected, busy, onSelect }: {
  cases: CreditCase[];
  selected: string;
  busy: boolean;
  onSelect: (caseId: string) => void;
}) {
  return (
    <nav className="client-list">
      <h2>授信案件</h2>
      {cases.map((c) => (
        <button key={c.case_id} disabled={busy} className={`client-item${c.case_id === selected ? " active" : ""}`}
          onClick={() => onSelect(c.case_id)}>
          <span className="client-name">
            {c.case_id} {c.borrower_name}
            {c.interested_party && <span className="tag tag-elderly">利害關係人</span>}
          </span>
          <span className="client-meta">
            {c.purpose_text}・{money(c.requested_amount)}・{c.secured ? "擔保" : "無擔保"}
          </span>
          <span className="client-meta">
            {c.status_label}
            {c.flag_count ? <span className="kyc kyc-expired">・疑點 {c.flag_count}</span> : null}
          </span>
        </button>
      ))}
    </nav>
  );
}
