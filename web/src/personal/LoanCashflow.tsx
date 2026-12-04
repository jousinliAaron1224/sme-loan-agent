import { money, type GoalResult } from "./finance";
import "./personal.css";

export interface LoanComparison {
  savings: number;
  scenarios: {
    label: string; before: number; after: { monthly_payment: number; remaining: number; verdict: string };
    goal_before: GoalResult | null; goal_after: GoalResult | null;
  }[];
}

function eta(goal: GoalResult) {
  return goal.eta ? `${goal.eta}（${goal.months} 個月）` : "每月結餘不足，無法預估";
}

export function LoanCashflow({ comparison }: { comparison: LoanComparison }) {
  return <details className="pf-loan-cashflow" open>
    <summary>月付與存款目標</summary>
    <div className="pf-table"><table>
      <thead><tr><th aria-label="比較項目" />{comparison.scenarios.map((s) => <th key={s.label} scope="col">{s.label}</th>)}</tr></thead>
      <tbody>
        <tr><th scope="row">借款前每月結餘</th>{comparison.scenarios.map((s) => <td key={s.label}>{money(s.before)}</td>)}</tr>
        <tr><th scope="row">新貸款月付</th>{comparison.scenarios.map((s) => <td key={s.label}>{money(s.after.monthly_payment)}</td>)}</tr>
        <tr><th scope="row">扣除新月付後結餘</th>{comparison.scenarios.map((s) => <td key={s.label}>{money(s.after.remaining)}<small>{s.after.verdict}</small></td>)}</tr>
        {comparison.scenarios[0]?.goal_before && <>
          <tr><th scope="row">借款前預估達標</th>{comparison.scenarios.map((s) => <td key={s.label}>{s.goal_before && eta(s.goal_before)}</td>)}</tr>
          <tr><th scope="row">借款後預估達標</th>{comparison.scenarios.map((s) => <td key={s.label}>{s.goal_after && eta(s.goal_after)}</td>)}</tr>
          <tr><th scope="row">借款後每月存款缺口</th>{comparison.scenarios.map((s) => <td key={s.label}>{s.goal_after && money(s.goal_after.monthly_gap)}</td>)}</tr>
        </>}
      </tbody>
    </table></div>
    <p>節省方案每月預估少支出 {money(comparison.savings)}。申請草稿採用您確認的現況收支。</p>
  </details>;
}
