import { useEffect, useRef, useState, type FormEvent } from "react";
import { displayText } from "../lib/displayText";
import { fetchCheckup, money, personalHref, review, savePlan, type Checkup, type Goal, type GoalResult, type Plan, type Scope } from "./finance";
import "./personal.css";

export function CheckupPage({ scope }: { scope: Scope }) {
  const [report, setReport] = useState<Checkup | null>(null);
  const [plan, setPlan] = useState<Plan | null>(null);
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);
  const [explaining, setExplaining] = useState(false);
  const [explanation, setExplanation] = useState("");
  const [descending, setDescending] = useState(true);
  const latest = useRef(0);
  const queue = useRef(Promise.resolve());

  useEffect(() => {
    let live = true;
    fetchCheckup(scope).then((data) => {
      if (live) { setReport(data); setPlan(data.plan); }
    }).catch((error: Error) => { if (live) setError(error.message); });
    return () => { live = false; };
  }, [scope]);

  function change(next: Plan) {
    if (!report) return;
    const activeScope = report.scope;
    const id = ++latest.current;
    setPlan(next);
    setSaving(true);
    setError("");
    setExplanation("");
    queue.current = queue.current.then(async () => {
      if (id !== latest.current) return;
      try {
        const updated = await savePlan(activeScope, next);
        if (id === latest.current) setReport(updated);
      } catch (error) {
        if (id === latest.current) setError((error as Error).message);
      } finally {
        if (id === latest.current) setSaving(false);
      }
    });
  }

  function toggle(id: string, checked: boolean) {
    if (!plan) return;
    const reductions = { ...plan.reductions };
    if (checked) reductions[id] = 0;
    else delete reductions[id];
    change({ ...plan, reductions });
  }

  async function explain() {
    if (!report) return;
    const id = latest.current;
    setExplaining(true);
    setError("");
    try {
      const result = await review(report.scope, "checkup");
      if (id === latest.current) setExplanation(result.text);
    } catch (error) {
      setError((error as Error).message);
    } finally {
      setExplaining(false);
    }
  }

  const totals = report && (descending ? [...report.categories].sort((a, b) => b.amount - a.amount) : report.categories);
  return (
    <div className="site-page personal-finance">
      <div className="pf-heading">
        <div><a href="#/personal">個人金融</a><h1>理財健檢</h1>
          {report && <p>{displayText(report.account)} · {report.scope.start} 至 {report.scope.end}</p>}</div>
        {report && <a className="pf-secondary" href={personalHref("accounts", report.scope)}>回帳本</a>}
      </div>
      {error && <p className="pf-error" role="alert">{displayText(error)}</p>}
      {(!report || !plan) && !error && <p role="status">正在計算收支</p>}
      {report && plan && <>
        <section className="pf-grid" aria-label="月底收支預估">
          <ValueCard label="月底預估收入" value={report.forecast.income} />
          <ValueCard label="月底預估支出" value={report.forecast.spending} />
          <ValueCard label="月底預估結餘" value={report.forecast.net} />
          <ValueCard label="節省生效後每月預估結餘" value={report.savings.net} />
        </section>
        <section className="pf-card">
          <div className="pf-section-title">
            <h2>月底支出怎麼算</h2>
            <button type="button" className="pf-secondary" disabled={saving || explaining} onClick={explain}>請 AI 解釋結果</button>
          </div>
          {explanation && <p className="pf-insight" role="status">{displayText(explanation)}</p>}
          <dl className="pf-categories">
            <div><dt>已發生的支出</dt><dd>{money(report.forecast.incurred)}</dd></div>
            <div><dt>月底前尚未扣的固定支出</dt><dd>{money(report.forecast.unpaid_fixed)}</dd></div>
            <div><dt>剩餘天數的日常支出推估</dt><dd>{money(report.forecast.remaining_variable)}</dd></div>
          </dl>
          <details>
            <summary>查看計算依據</summary>
            <p>已發生支出採 {report.forecast.period_start} 至 {report.scope.end} 的帳本交易，計算至 {report.forecast.month_end} 月底。</p>
            <p>所選期間的日常支出 {money(report.forecast.daily_spending)} ÷ {report.forecast.sample_days} 天，日均約 {money(report.forecast.daily_average)}。以未四捨五入的日均乘剩餘 {report.forecast.remaining_days} 天。</p>
            {report.forecast.unpaid.length > 0 && <ul>
              {report.forecast.unpaid.map((charge) => <li key={charge.id}>
                {charge.name} {money(charge.amount)}，預計 {charge.due}（最近扣款 {charge.last_date}）。
              </li>)}
            </ul>}
          </details>
          <label className="pf-toggle">
            <input type="checkbox" checked={plan.include_one_off} onChange={(e) => change({ ...plan, include_one_off: e.target.checked })} />
            將一次性支出納入未來日常支出推估
          </label>
          {report.one_off_transactions.length > 0 && <ul>{report.one_off_transactions.map((t) =>
            <li key={t.txn_id}>{t.date} · {t.description} · {money(t.spending)}</li>)}</ul>}
        </section>
        <section className="pf-split" aria-label="消費總表與節省選擇">
          <div className="pf-card">
            <div className="pf-section-title"><h2>所選期間支出</h2>
              <button className="pf-secondary" type="button" onClick={() => setDescending((v) => !v)} aria-pressed={descending}>按金額降序</button></div>
            <div className="pf-table"><table>
              <thead><tr><th scope="col">類別</th><th scope="col" aria-sort={descending ? "descending" : "none"}>金額</th></tr></thead>
              <tbody>{totals?.map((item) => <tr key={item.name}><th scope="row">{item.name}</th><td>{money(item.amount)}</td></tr>)}</tbody>
            </table></div>
          </div>
          <div className="pf-card">
            <div className="pf-section-title"><h2>可調整的每月支出</h2><b>每月節省 {money(report.savings.amount)}</b></div>
            {report.options.filter((item) => item.cap > 0 || item.id in plan.reductions).map((item) => {
              const chosen = item.id in plan.reductions;
              const applied = report.savings.applied.find((cut) => cut.id === item.id);
              return (
                <div className="pf-adjustment" key={item.id}>
                  <label className="pf-toggle">
                    <input type="checkbox" checked={chosen} onChange={(e) => toggle(item.id, e.target.checked)} />
                    <span>{item.name}<small>{item.kind} · {money(item.cap)}/月</small></span>
                  </label>
                  {chosen && <label className="pf-cut">每月少花
                    <input aria-label={`${item.name}每月少花金額`} type="number" min={0} max={100_000_000} step={1}
                      value={plan.reductions[item.id] || ""} onChange={(e) => {
                        if (!e.target.validity.valid) return;
                        change({ ...plan, reductions: { ...plan.reductions, [item.id]: Number(e.target.value) } });
                      }} />元
                  </label>}
                  {!saving && applied && applied.applied < applied.requested && <small>按可調整餘額計入 {money(applied.applied)}。</small>}
                </div>
              );
            })}
            {saving && <p role="status">正在重算</p>}
          </div>
        </section>
        <section className="pf-card">
          <h2>存款目標</h2>
          <GoalForm key={JSON.stringify(report.plan.goal)} goal={report.plan.goal} onSave={(goal) => change({ ...plan, goal })} />
          {report.goals.current && report.goals.adjusted && <GoalTable current={report.goals.current} adjusted={report.goals.adjusted} />}
        </section>
        <div className="pf-actions">
          {report.actual && (saving || error
            ? <button type="button" className="pf-primary" disabled>接續個人信貸</button>
            : <a className="pf-primary" href={personalHref("loan", report.scope)}>接續個人信貸</a>)}
        </div>
      </>}
    </div>
  );
}

function ValueCard({ label, value }: { label: string; value: number }) {
  return <div className="pf-card"><h2>{label}</h2><p className="pf-value">{money(value)}</p></div>;
}

function GoalForm({ goal, onSave }: { goal: Goal | null; onSave: (goal: Goal) => void }) {
  const demo = { target: 30000, saved: 0, months: 10 };
  const [draft, setDraft] = useState({ target: goal?.target.toString() ?? "", saved: goal?.saved.toString() ?? "0", months: goal?.months.toString() ?? "" });

  function submit(event: FormEvent) {
    event.preventDefault();
    onSave({ target: Number(draft.target), saved: Number(draft.saved), months: Number(draft.months) });
  }

  return (
    <form className="pf-filters" onSubmit={submit}>
      <label>目標金額（元）<input type="number" min={1} max={100_000_000} step={1} required value={draft.target} onChange={(e) => setDraft({ ...draft, target: e.target.value })} /></label>
      <label>已存金額（元）<input type="number" min={0} max={100_000_000} step={1} required value={draft.saved} onChange={(e) => setDraft({ ...draft, saved: e.target.value })} /></label>
      <label>期限（月）<input type="number" min={1} max={600} step={1} required value={draft.months} onChange={(e) => setDraft({ ...draft, months: e.target.value })} /></label>
      <button className="pf-secondary">試算目標</button>
      <button type="button" className="pf-link" onClick={() => onSave(demo)}>帶入 3 萬元目標</button>
    </form>
  );
}

function GoalTable({ current, adjusted }: { current: GoalResult; adjusted: GoalResult }) {
  const eta = (result: GoalResult) => result.eta === null ? "每月結餘不足，無法預估" : `${result.months} 個月 · ${result.eta}`;
  return <div className="pf-table"><table>
    <thead><tr><th>目標期限 {current.deadline}</th><th>現況</th><th>節省方案生效後</th></tr></thead>
    <tbody>
      <tr><th scope="row">每月應存</th><td>{money(current.required_monthly)}</td><td>{money(adjusted.required_monthly)}</td></tr>
      <tr><th scope="row">每月缺口</th><td>{money(current.monthly_gap)}</td><td>{money(adjusted.monthly_gap)}</td></tr>
      <tr><th scope="row">預估達標時間</th><td>{eta(current)}</td><td>{eta(adjusted)}</td></tr>
    </tbody>
  </table></div>;
}
