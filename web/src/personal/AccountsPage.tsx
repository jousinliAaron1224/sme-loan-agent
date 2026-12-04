import { displayText } from "../lib/displayText";
import { useEffect, useState, type FormEvent } from "react";
import { FinanceWorkspace } from "./FinanceWorkspace";
import { classify, fetchLedger, financeChat, money, personalHref, review, type Ledger, type LedgerFocus, type Recurring, type Review, type Scope, type SubscriptionDetails, type Transaction } from "./finance";
import "./personal.css";

export function AccountsPage({ initialScope }: { initialScope: Scope }) {
  const [book, setBook] = useState<Ledger | null>(null);
  const [scope, setScope] = useState(initialScope);
  const [category, setCategory] = useState("");
  const [appliedCategory, setAppliedCategory] = useState("");
  const [analysis, setAnalysis] = useState<Review | null>(null);
  const [focus, setFocus] = useState<LedgerFocus>();
  const [subscriptions, setSubscriptions] = useState<SubscriptionDetails>();
  const [selected, setSelected] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    let live = true;
    fetchLedger(initialScope).then((data) => {
      if (live) { setBook(data); setScope(data.scope); }
    }).catch((error: Error) => { if (live) setError(error.message); });
    return () => { live = false; };
  }, [initialScope]);

  useEffect(() => {
    if (focus) showDetails(focus);
  }, [focus]);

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
      setFocus(undefined);
      setSubscriptions(undefined);
      setSelected([]);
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
      if (focus?.txn_id === txn_id) setFocus({ ...focus, txn_id: undefined });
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

  async function ask(text: string) {
    if (!book) throw new Error("請先選擇查詢範圍。");
    setBusy(true);
    try {
      const context: LedgerFocus | undefined = focus ?? (appliedCategory ? { section: "transactions", category: appliedCategory } : undefined);
      const reply = await financeChat({ page: "ledger", scope: book.scope, text, selected, context });
      if (reply.focus?.category !== undefined || reply.focus?.txn_id) {
        const nextCategory = reply.focus.category ?? "";
        if (nextCategory !== appliedCategory) {
          setBook(await fetchLedger(book.scope, nextCategory));
          setAppliedCategory(nextCategory);
        }
        setCategory(nextCategory);
      }
      if (reply.focus) setFocus(reply.focus);
      if (reply.review) setAnalysis(reply.review);
      if (reply.subscriptions) setSubscriptions(reply.subscriptions);
      if (reply.selected) setSelected(reply.selected);
      return reply.text;
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="site-page personal-finance">
      <div className="pf-heading">
        <h1>帳戶與支出</h1>
        {book && <a className="pf-primary" href={personalHref("checkup", book.scope)}>用這段資料做健檢</a>}
      </div>
      <FinanceWorkspace key={JSON.stringify(book?.scope)} greeting="您可以問這段期間花了多少錢，或請我解釋帳目上的名詞。"
        optionTitle="查詢選項" options={[
          { label: "查詢全部花費", prompt: "我這段時間的全部花費多少？" },
          { label: "每月訂閱", prompt: "列出我每月的訂閱" },
          { label: "每日餐費", prompt: "這段期間每天餐費多少" },
          { label: "核對交易分類", prompt: "幫我確認待分類交易" },
        ]}
        disabled={!book || busy} onMessage={ask}
        actions={!!selected.length && book && <a className="pf-primary" href={personalHref("checkup", book.scope, selected)}>拿這些支出做健檢</a>}>
      {error && <p className="pf-error" role="alert">{error}</p>}
      {!book && !error && <p role="status">正在讀取帳本</p>}
      {book && <>
        <section className="pf-grid" aria-label="帳戶餘額">
          {book.accounts.map((account) => <div className="pf-card" key={account.account_id}>
            <h2>{account.type} <span className="pf-muted">•••• {account.last_four}</span></h2>
            <p className="pf-value">{money(account.balance)}</p>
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
          <Summary label="貸款還款" amount={book.totals.debt} />
          <Summary label="期間支出合計" amount={book.totals.spending} />
        </section>
        <section className="pf-card">
          <h2>消費類別</h2>
          <dl className="pf-categories">{book.categories.map((item) => <div key={item.name}><dt>{item.name}</dt><dd>{money(item.amount)}</dd></div>)}</dl>
        </section>
        <section className="pf-card" id="pf-subscriptions">
          <div className="pf-section-title">
            <h2>{subscriptions ? "訂閱明細" : "訂閱與固定扣款"}</h2>
            {subscriptions && <button className="pf-secondary" onClick={() => setSubscriptions(undefined)}>顯示全部扣款</button>}
          </div>
          {subscriptions ? <p>{book.scope.start} 至 {book.scope.end} 已扣 {money(subscriptions.period_total)}，每月已確認訂閱 {money(subscriptions.monthly_total)}。</p>
            : <p>每月固定扣款 {money(book.fixed_monthly)}，其中訂閱 {money(book.subscription_monthly)}。</p>}
          <RecurringList rows={subscriptions?.rows ?? book.recurring.filter((item) => item.known)} />
        </section>
        <section className="pf-card" id="pf-transactions">
          <div className="pf-section-title"><h2>每日花費</h2><button type="button" className="pf-secondary" disabled={busy} onClick={analyze}>請 AI 核對交易</button></div>
          {analysis && <div className="pf-insight" aria-live="polite">
            <p>{displayText(analysis.text)}</p>
            {analysis.possible.length > 0 && <><h3>可能的固定扣款</h3><RecurringList rows={analysis.possible} /></>}
          </div>}
          {!book.days.length && <p>這段期間沒有符合條件的交易。</p>}
          {book.days.map((day, index) => (
            <details className="pf-day" key={day.date} open={index === 0 || day.transactions.some((row) =>
              row.txn_id === focus?.txn_id || (row.category === "待分類" && row.spending > 0))}>
              <summary>{day.date}<span>{money(day.spending)}</span></summary>
              <div className="pf-table"><table>
                <thead><tr><th>交易</th><th>金額</th><th>類別</th></tr></thead>
                <tbody>{day.transactions.map((row) => (
                  <tr key={row.txn_id} id={`pf-txn-${row.txn_id}`} className={row.txn_id === focus?.txn_id ? "pf-target" : undefined}>
                    <th scope="row">{row.description}
                      <small>{book.accounts.find((a) => a.account_id === row.account_id)?.last_four}
                        {row.one_off ? " · 一次性支出" : row.subscription ? " · 訂閱" : ""}</small>
                    </th>
                    <td>{money(row.amount)}{row.excluded && <small>{row.excluded}</small>}</td>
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
      </FinanceWorkspace>
    </div>
  );
}

function showDetails(focus: LedgerFocus) {
  const row = focus.txn_id && document.getElementById(`pf-txn-${focus.txn_id}`);
  (row || document.getElementById(`pf-${focus.section}`))?.scrollIntoView({ block: "start", behavior: "smooth" });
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
          <th scope="row">{row.name}<small>{!row.known ? "待確認" : row.subscription ? "訂閱" : "固定扣款"}</small></th>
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
