import { displayText } from "../lib/displayText";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { FinanceWorkspace } from "./FinanceWorkspace";
import { fetchCheckup, financeChat, money, personalHref, review, savePlan, type Checkup, type Goal, type GoalResult, type Plan, type Scope } from "./finance";
import "./personal.css";

export function CheckupPage({ scope, selected }: { scope: Scope; selected: string[] }) {
  const [report, setReport] = useState<Checkup | null>(null);
  const [plan, setPlan] = useState<Plan | null>(null);
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [chatBusy, setChatBusy] = useState(false);
  const [preview, setPreview] = useState<Checkup | null>(null);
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

  useEffect(() => {
    if (preview) document.getElementById("pf-plan-preview")?.scrollIntoView({ block: "start" });
  }, [preview]);

  function change(next: Plan) {
    if (!report || chatBusy || confirming) return;
    const activeScope = report.scope;
    const id = ++latest.current;
    setPreview(null);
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

  async function ask(text: string) {
    if (!report) return "收支資料載入後就可以開始試算。";
    setChatBusy(true);
    try {
      const result = await financeChat({ page: "checkup", scope: report.scope, text, plan: preview?.plan ?? report.plan, selected });
      if (result.preview) setPreview(result.preview);
      return result.text;
    } finally {
      setChatBusy(false);
    }
  }

  async function confirmPreview() {
    if (!preview || !report || saving || confirming || chatBusy) return;
    setConfirming(true);
    setError("");
    try {
      const updated = await savePlan(report.scope, preview.plan);
      setReport(updated);
      setPlan(updated.plan);
      setPreview(null);
      setExplanation("");
    } catch (error) {
      setError((error as Error).message);
    } finally {
      setConfirming(false);
    }
  }

  const totals = report && (descending ? [...report.categories].sort((a, b) => b.amount - a.amount) : report.categories);
  const transferred = report?.options.filter((item) => selected.includes(item.id)) ?? [];
  const locked = chatBusy || confirming;
  return (
    <div className="site-page personal-finance">
      <div className="pf-heading">
        <div><h1>理財健檢</h1>{report && <p>{report.account}</p>}</div>
        {report && <a className="pf-secondary" href={personalHref("accounts", report.scope)}>回帳本</a>}
      </div>
      <FinanceWorkspace greeting="您可以問目前的試算結果、請我解釋欄位，或告訴我想調整的存款目標。"
        optionTitle="健檢選項" options={[
          { label: "設定存款目標", target: "pf-savings-goal" },
          { label: "調整每月支出", target: "pf-monthly-adjustments" },
          { label: "解釋預估結餘", prompt: "月底預估結餘是什麼？" },
          ...(transferred.length ? [{ label: "加入帳本支出", prompt: "把剛才那幾筆加進試算" }] : []),
        ]}
        disabled={!report || saving || locked || explaining} onMessage={ask}>
      {error && <p className="pf-error" role="alert">{error}</p>}
      {(!report || !plan) && !error && <p role="status">正在計算收支</p>}
      {report && plan && <>
        {transferred.length > 0 && <p className="pf-insight">從帳本帶入 {transferred.map((item) => item.name).join("、")}</p>}
        {preview && <section className="pf-card pf-preview" id="pf-plan-preview" aria-label="方案預覽">
          <h2>方案預覽</h2>
          {preview.plan.goal && <p>存款目標 {money(preview.plan.goal.target)}，期限 {preview.plan.goal.months} 個月，已存 {money(preview.plan.goal.saved)}。</p>}
          <p>每月預估結餘 <strong>{money(preview.forecast.net)} → {money(preview.savings.net)}</strong></p>
          {preview.savings.applied.length > 0 && <dl className="pf-categories">
            {preview.savings.applied.map((cut) => <div key={cut.id}>
              <dt>{preview.options.find((item) => item.id === cut.id)?.name ?? cut.id}</dt>
              <dd>每月少花 {money(cut.applied)}</dd>
              {cut.applied !== cut.requested && <small>原先試算 {money(cut.requested)}</small>}
            </div>)}
          </dl>}
          {preview.goals.current && <GoalTable current={preview.goals.current} adjusted={preview.savings.amount > 0 ? preview.goals.adjusted : null} />}
          <div className="pf-inline">
            <button type="button" className="pf-primary" onClick={confirmPreview} disabled={locked || saving}>{confirming ? "儲存中" : "確認並儲存"}</button>
            <button type="button" className="pf-secondary" onClick={() => setPreview(null)} disabled={locked}>取消預覽</button>
          </div>
        </section>}
        <section className="pf-grid" aria-label="月底收支預估">
          <ValueCard label="月底預估收入" value={report.forecast.income} />
          <ValueCard label="月底預估支出" value={report.forecast.spending} />
          <ValueCard label="月底預估結餘" value={report.forecast.net} />
          {report.savings.amount > 0 && <ValueCard label="節省後預估結餘" value={report.savings.net} />}
        </section>
        <section className="pf-card">
          <div className="pf-section-title">
            <h2>預估支出明細</h2>
            <button type="button" className="pf-secondary" disabled={saving || explaining || locked} onClick={explain}>請 AI 解釋結果</button>
          </div>
          {explanation && <p className="pf-insight" role="status">{displayText(explanation)}</p>}
          <dl className="pf-categories">
            <div><dt>已入帳支出</dt><dd>{money(report.forecast.incurred)}</dd></div>
            <div><dt>待扣固定支出</dt><dd>{money(report.forecast.unpaid_fixed)}</dd></div>
            <div><dt>剩餘日常支出</dt><dd>{money(report.forecast.remaining_variable)}</dd></div>
          </dl>
          <details>
            <summary>查看計算依據</summary>
            <p>剩餘日常支出以所選期間的日均支出估算，{money(report.forecast.daily_spending)} ÷ {report.forecast.sample_days} 天 × {report.forecast.remaining_days} 天。</p>
            {report.forecast.unpaid.length > 0 && <ul>
              {report.forecast.unpaid.map((charge) => <li key={charge.id}>
                {charge.name} {money(charge.amount)}
              </li>)}
            </ul>}
          </details>
          {report.one_off_transactions.length > 0 && <>
            <label className="pf-toggle">
              <input type="checkbox" checked={plan.include_one_off} disabled={locked} onChange={(e) => change({ ...plan, include_one_off: e.target.checked })} />
              將一次性支出納入預估
            </label>
            <ul>{report.one_off_transactions.map((t) =>
              <li key={t.txn_id}>{t.description} · {money(t.spending)}</li>)}</ul>
          </>}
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
          <div className="pf-card" id="pf-monthly-adjustments" tabIndex={-1}>
            <div className="pf-section-title">
              <h2>可調整的每月支出</h2>
              {report.savings.amount > 0 && <b>每月節省 {money(report.savings.amount)}</b>}
            </div>
            {report.options.filter((item) => item.cap > 0 || item.id in plan.reductions).map((item) => {
              const chosen = item.id in plan.reductions;
              const applied = report.savings.applied.find((cut) => cut.id === item.id);
              return (
                <div className="pf-adjustment" key={item.id}>
                  <label className="pf-toggle">
                    <input type="checkbox" checked={chosen} disabled={locked} onChange={(e) => toggle(item.id, e.target.checked)} />
                    <span>{item.name}<small>{item.kind} · {money(item.cap)}/月</small></span>
                  </label>
                  {chosen && <label className="pf-cut">每月少花
                    <input aria-label={`${item.name}每月少花金額`} type="number" min={0} max={100_000_000} step={1} disabled={locked}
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
        <section className="pf-card" id="pf-savings-goal" tabIndex={-1}>
          <h2>存款目標</h2>
          <GoalForm key={JSON.stringify(report.plan.goal)} goal={report.plan.goal} disabled={locked} onSave={(goal) => change({ ...plan, goal })} />
          {report.goals.current && <GoalTable
            current={report.goals.current}
            adjusted={report.savings.amount > 0 ? report.goals.adjusted : null}
          />}
        </section>
        <div className="pf-actions">
          {report.actual && (saving || error || locked || preview
            ? <button type="button" className="pf-primary" disabled>接續個人信貸</button>
            : <a className="pf-primary" href={personalHref("loan", report.scope)}>接續個人信貸</a>)}
        </div>
      </>}
      </FinanceWorkspace>
    </div>
  );
}

function ValueCard({ label, value }: { label: string; value: number }) {
  return <div className="pf-card"><h2>{label}</h2><p className="pf-value">{money(value)}</p></div>;
}

function GoalForm({ goal, disabled, onSave }: { goal: Goal | null; disabled: boolean; onSave: (goal: Goal) => void }) {
  const [draft, setDraft] = useState({ target: goal?.target.toString() ?? "", saved: goal?.saved.toString() ?? "0", months: goal?.months.toString() ?? "" });

  function submit(event: FormEvent) {
    event.preventDefault();
    if (!disabled) onSave({ target: Number(draft.target), saved: Number(draft.saved), months: Number(draft.months) });
  }

  return (
    <form className="pf-filters" onSubmit={submit}>
      <label>目標金額（元）<input type="number" min={1} max={100_000_000} step={1} required disabled={disabled} value={draft.target} onChange={(e) => setDraft({ ...draft, target: e.target.value })} /></label>
      <label>已存金額（元）<input type="number" min={0} max={100_000_000} step={1} required disabled={disabled} value={draft.saved} onChange={(e) => setDraft({ ...draft, saved: e.target.value })} /></label>
      <label>期限（月）<input type="number" min={1} max={600} step={1} required disabled={disabled} value={draft.months} onChange={(e) => setDraft({ ...draft, months: e.target.value })} /></label>
      <button className="pf-secondary" disabled={disabled}>試算目標</button>
    </form>
  );
}

function GoalTable({ current, adjusted }: { current: GoalResult; adjusted: GoalResult | null }) {
  const eta = (result: GoalResult) => result.eta === null ? "每月結餘不足，無法預估" : `${result.months} 個月 · ${result.eta}`;
  return <div className="pf-table"><table>
    <thead><tr><th>存款試算</th><th>現況</th>{adjusted && <th>節省後</th>}</tr></thead>
    <tbody>
      <tr><th scope="row">每月應存</th><td>{money(current.required_monthly)}</td>{adjusted && <td>{money(adjusted.required_monthly)}</td>}</tr>
      <tr><th scope="row">每月缺口</th><td>{money(current.monthly_gap)}</td>{adjusted && <td>{money(adjusted.monthly_gap)}</td>}</tr>
      <tr><th scope="row">預估達標時間</th><td>{eta(current)}</td>{adjusted && <td>{eta(adjusted)}</td>}</tr>
    </tbody>
  </table></div>;
}
