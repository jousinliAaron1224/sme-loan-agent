import { useEffect, useState, type FormEvent } from "react";
import { displayText } from "../lib/displayText";
import { classify, fetchLedger, money, personalHref, review, type Ledger, type Recurring, type Review, type Scope, type Transaction } from "./finance";
import "./personal.css";

export function AccountsPage({ initialScope }: { initialScope: Scope }) {
  const [book, setBook] = useState<Ledger | null>(null);
  const [scope, setScope] = useState(initialScope);
  const [category, setCategory] = useState("");
  const [appliedCategory, setAppliedCategory] = useState("");
  const [analysis, setAnalysis] = useState<Review | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    let live = true;
    fetchLedger(initialScope).then((data) => {
      if (live) { setBook(data); setScope(data.scope); }
    }).catch((error: Error) => { if (live) setError(error.message); });
    return () => { live = false; };
  }, [initialScope]);

  async function filter(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      const data = await fetchLedger(scope, category);
      setBook(data);
      setScope(data.scope);
      setAppliedCategory(category);
      setAnalysis(null);
    } catch (error) {
      setError((error as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function update(txn_id: string, next: string) {
    if (!book) return;
    setBusy(true);
    setError("");
    try {
      await classify(txn_id, next);
      setBook(await fetchLedger(book.scope, appliedCategory));
      setAnalysis(null);
    } catch (error) {
      setError((error as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function analyze() {
    if (!book) return;
    setBusy(true);
    setError("");
    try {
      setAnalysis(await review(book.scope, "ledger"));
    } catch (error) {
      setError((error as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="site-page personal-finance">
      <div className="pf-heading">
        <div><a href="#/personal">個人金融</a><h1>帳戶與支出</h1>{book && <p>{displayText(book.source)} · 資料日期 {book.as_of}</p>}</div>
        {book && <a className="pf-primary" href={personalHref("checkup", book.scope)}>用這段資料做健檢</a>}
      </div>
      {error && <p className="pf-error" role="alert">{displayText(error)}</p>}
      {!book && !error && <p role="status">正在讀取帳本</p>}
      {book && <>
        <section className="pf-grid" aria-label="帳戶餘額">
          {book.accounts.map((account) => <div className="pf-card" key={account.account_id}>
            <h2>{account.type} <span className="pf-muted">•••• {account.last_four}</span></h2>
            <p className="pf-value">{money(account.balance)}</p>
            <p className="pf-muted">新臺幣餘額 · {account.as_of}</p>
          </div>)}
        </section>
        <form className="pf-card pf-filters" onSubmit={filter}>
          <label>帳戶<select value={scope.account_id} onChange={(e) => setScope({ ...scope, account_id: e.target.value })}>
            <option value="">所有帳戶</option>
            {book.accounts.map((a) => <option key={a.account_id} value={a.account_id}>{a.type} •••• {a.last_four}</option>)}
          </select></label>
          <label>起日<input type="date" min={book.period_start} max={scope.end || book.as_of} value={scope.start} onChange={(e) => setScope({ ...scope, start: e.target.value })} required /></label>
          <label>迄日<input type="date" min={scope.start || book.period_start} max={book.as_of} value={scope.end} onChange={(e) => setScope({ ...scope, end: e.target.value })} required /></label>
          <label>類別<select value={category} onChange={(e) => setCategory(e.target.value)}>
            <option value="">全部交易</option>
            {book.categories.map((item) => <option key={item.name}>{item.name}</option>)}
          </select></label>
          <button className="pf-secondary" disabled={busy}>套用篩選</button>
        </form>
        <section className="pf-grid" aria-label="期間收支">
          <Summary label="期間收入" amount={book.totals.income} />
          <Summary label="生活支出" amount={book.totals.living} />
          <Summary label="既有貸款月付" amount={book.totals.debt} />
          <Summary label="期間支出合計" amount={book.totals.spending} />
        </section>
        <section className="pf-card">
          <h2>消費類別</h2>
          <dl className="pf-categories">{book.categories.map((item) => <div key={item.name}><dt>{item.name}</dt><dd>{money(item.amount)}</dd></div>)}</dl>
        </section>
        <section className="pf-card">
          <h2>訂閱與固定扣款</h2>
          <p>每月固定扣款 {money(book.fixed_monthly)}，其中訂閱 {money(book.subscription_monthly)}。</p>
          <RecurringList rows={book.recurring.filter((item) => item.known)} />
        </section>
        <section className="pf-card">
          <div className="pf-section-title"><h2>每日花費</h2><button type="button" className="pf-secondary" disabled={busy} onClick={analyze}>請 AI 核對交易</button></div>
          {analysis && <div className="pf-insight" aria-live="polite">
            <p>{displayText(analysis.text)}</p>
            {analysis.possible.length > 0 && <><h3>可能的固定扣款</h3><RecurringList rows={analysis.possible} /></>}
          </div>}
          {appliedCategory && <p>交易類別：{appliedCategory}</p>}
          {!book.days.length && <p>這段期間沒有符合條件的交易。</p>}
          {book.days.map((day, index) => (
            <details className="pf-day" key={day.date} open={index === 0 || day.transactions.some((row) => row.category === "待分類" && row.spending > 0)}>
              <summary>{day.date}<span>{money(day.spending)}</span></summary>
              <div className="pf-table"><table>
                <thead><tr><th>交易</th><th>原始金額</th><th>計入支出</th><th>類別</th></tr></thead>
                <tbody>{day.transactions.map((row) => (
                  <tr key={row.txn_id}>
                    <th scope="row">{row.description}
                      <small>{book.accounts.find((a) => a.account_id === row.account_id)?.last_four}
                        {row.one_off ? " · 一次性支出" : row.subscription ? " · 訂閱" : ""}</small>
                    </th>
                    <td>{money(row.amount)}</td>
                    <td>{money(row.spending)}{row.excluded && <small>{row.excluded}</small>}</td>
                    <td>{row.spending > 0 && row.kind !== "loan"
                      ? <CategoryEditor key={row.category} row={row} categories={book.categories.map((c) => c.name).filter((c) => c !== "既有貸款月付")}
                          suggestion={analysis?.suggestions.find((s) => s.txn_id === row.txn_id)} disabled={busy} onSave={update} />
                      : row.category || "—"}</td>
                  </tr>
                ))}</tbody>
              </table></div>
            </details>
          ))}
        </section>
      </>}
    </div>
  );
}

function Summary({ label, amount }: { label: string; amount: number }) {
  return <div className="pf-card"><h2>{label}</h2><p className="pf-value">{money(amount)}</p></div>;
}

function RecurringList({ rows }: { rows: Recurring[] }) {
  if (!rows.length) return <p>這段範圍沒有已辨識的扣款。</p>;
  return (
    <div className="pf-table"><table>
      <thead><tr><th>項目</th><th>最近扣款</th><th>頻率</th><th>每月金額</th><th>帳本來源</th></tr></thead>
      <tbody>{rows.map((row) => (
        <tr key={row.id}>
          <th scope="row">{row.name}<small>{row.subscription ? "訂閱" : row.known ? "固定扣款" : "待確認"}</small></th>
          <td>{row.last_date}</td><td>{row.known ? "每月" : "疑似每月"}</td><td>{money(row.monthly_amount)}</td>
          <td><details><summary>原始交易</summary><ul>
            {row.transactions.map((t) => <li key={t.txn_id}>{t.date} · {t.description} · {money(t.amount)}</li>)}
          </ul></details></td>
        </tr>
      ))}</tbody>
    </table></div>
  );
}

function CategoryEditor({ row, categories, suggestion, disabled, onSave }: {
  row: Transaction; categories: string[]; suggestion?: Review["suggestions"][number]; disabled: boolean;
  onSave: (id: string, value: string) => Promise<void>;
}) {
  const [category, setCategory] = useState(row.category ?? "待分類");
  return (
    <div className="pf-classify">
      <div className="pf-inline">
        <select aria-label={`${row.description}的類別`} value={category} onChange={(e) => setCategory(e.target.value)} disabled={disabled}>
          {categories.map((name) => <option key={name}>{name}</option>)}
        </select>
        {category !== row.category && <button type="button" className="pf-secondary" disabled={disabled} onClick={() => onSave(row.txn_id, category)}>確認類別</button>}
      </div>
      {suggestion && <><small>{suggestion.question}</small>
        <button type="button" className="pf-link" disabled={disabled} onClick={() => onSave(row.txn_id, suggestion.category)}>確認為{suggestion.category}</button>
      </>}
    </div>
  );
}
