// 程式產生的建議書資料（工具結果）的通用顯示：純量 → 兩欄表；物件陣列 → 表格。
// 數字：0～1 之間且鍵名像比例的顯示成百分比，大數字加千分位。不解析 HTML。

const PCT_KEYS = /(return|volatility|drawdown|worst|weight|ratio|pct|share|_12m|rate|probability)/i;
const HIDE = new Set(["note", "_events", "doc_id", "assumptions"]);

// 常見欄位的中文名稱；沒列到的顯示原欄位名
const LABELS: Record<string, string> = {
  risk_profile: "風險屬性", assessed_on: "KYC 評估日", expires_on: "KYC 到期日", horizon_years: "投資期限（年）",
  objective: "投資目的", age: "年齡", is_elderly: "高齡客戶", investable_assets: "可投資資產", monthly_expense: "每月支出",
  goals: "目標", type: "類型", target_amount: "目標金額", years: "年數", current_amount: "目前金額",
  monthly_withdrawal: "每月提領", monthly_contribution: "每月投入", product_id: "商品", name: "名稱", rr: "RR",
  weight: "比例", amount_twd: "金額（元）", action: "動作", asset_class: "資產類別", region: "區域", currency: "幣別",
  prr: "PRR", weighted_rr: "加權 RR", annual_return: "年化報酬", annual_volatility: "年化波動", max_drawdown: "最大回撤",
  worst_12m: "最差 12 個月", months: "月數", total_amount_twd: "總金額（元）", total_amount: "總金額（元）",
  risk_limit: "可承受 RR 上限", prr_exceeds_limit: "PRR 超限", prr_within_limit: "PRR 在上限內",
  id: "情境", worst_value: "最低淨值（元）", loss_twd: "損失（元）", loss_pct: "損失比例", months_to_recover: "回本月數",
  holding_id: "部位", unrealized_pnl_twd: "未實現損益（元）", held_months: "持有月數", management_pct: "經理費 %",
  annual_fee_twd: "年費（元）", redemption_days: "贖回天數", lockup_months: "閉鎖月數", maturity_months: "到期月數",
  years_sustainable: "可支應年數", sufficient: "足夠", gap: "缺口", required_principal: "所需本金",
  projected_value: "預估終值", required_monthly_contribution: "所需每月投入", kyc: "KYC", customer_id: "客戶編號",
  monte_carlo: "蒙地卡羅（歷史月報酬重抽樣）", success_probability: "達成機率", success_criterion: "達成條件",
  end_value_p10: "期末第 10 百分位", end_value_p50: "期末第 50 百分位", end_value_p90: "期末第 90 百分位",
  runs: "模擬次數", seed: "種子", sample_months: "抽樣月數", depleted_runs: "用完的次數",
  median_depletion_month: "用完月份中位數", plan_id: "方案", method: "方法", sample_period: "資料期間",
  months_sustainable: "可支應月數", required_annual_return: "所需年報酬", total_withdrawal: "總提領",
};
const label = (k: string) => LABELS[k] ?? k;
const VALUE_LABELS: Record<string, string> = {
  retirement_income: "退休提領", education: "教育金", growth: "資產成長", regular_saving: "定期儲蓄",
  keep: "保留", new: "新增", historical: "歷史情境", hypothetical: "假設情境",
};

export function fmt(key: string, v: unknown): string {
  if (v === null || v === undefined) return "—";
  if (typeof v === "number") {
    if (PCT_KEYS.test(key) && Math.abs(v) <= 1.5 && !Number.isInteger(v)) return `${(v * 100).toFixed(1)}%`;
    return Number.isInteger(v) ? v.toLocaleString() : v.toLocaleString(undefined, { maximumFractionDigits: 2 });
  }
  if (typeof v === "boolean") return v ? "是" : "否";
  if (typeof v === "string" && VALUE_LABELS[v]) return VALUE_LABELS[v];
  if (Array.isArray(v)) return v.map((x) => (typeof x === "object" && x !== null ? JSON.stringify(x) : String(x))).join("、");
  if (typeof v === "object") return Object.entries(v as Record<string, unknown>).map(([k, x]) => `${k} ${fmt(k, x)}`).join("、");
  return String(v);
}

function Table({ rows }: { rows: Record<string, unknown>[] }) {
  const cols = Array.from(new Set(rows.flatMap((r) => Object.keys(r)))).filter((c) => !HIDE.has(c)).slice(0, 8);
  return (
    <table className="md-table data-table">
      <thead>
        <tr>{cols.map((c) => <th key={c}>{label(c)}</th>)}</tr>
      </thead>
      <tbody>
        {rows.map((r, i) => (
          <tr key={i}>{cols.map((c) => <td key={c}>{fmt(c, r[c])}</td>)}</tr>
        ))}
      </tbody>
    </table>
  );
}

export function DataView({ data, depth = 0 }: { data: Record<string, unknown>; depth?: number }) {
  const scalars: [string, unknown][] = [];
  const blocks: React.ReactNode[] = [];
  for (const [k, v] of Object.entries(data)) {
    if (HIDE.has(k)) continue;
    if (Array.isArray(v) && v.length && typeof v[0] === "object" && v[0] !== null) {
      blocks.push(
        <div key={k} className="data-block">
          <div className="drawer-label">{label(k)}</div>
          <Table rows={v as Record<string, unknown>[]} />
        </div>,
      );
    } else if (v && typeof v === "object" && !Array.isArray(v) && depth < 1 && Object.keys(v).length > 3) {
      blocks.push(
        <div key={k} className="data-block">
          <div className="drawer-label">{label(k)}</div>
          <DataView data={v as Record<string, unknown>} depth={depth + 1} />
        </div>,
      );
    } else {
      scalars.push([k, v]);
    }
  }
  return (
    <div className="data-view">
      {scalars.length > 0 && (
        <dl className="drawer-meta">
          {scalars.map(([k, v]) => [<dt key={`t${k}`}>{label(k)}</dt>, <dd key={`d${k}`}>{fmt(k, v)}</dd>])}
        </dl>
      )}
      {blocks}
    </div>
  );
}
