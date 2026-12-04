/** 後台收件（交接 #2 #4 #5）：企業端送件 → 行員看案件、推進節點。API：/api/intake/*（要登入）。 */
import { useCallback, useEffect, useState } from "react";
import { authFetch } from "../api";
import "./intake.css";

type Node = { id: string; label: string; status: string; done_at: string; by: string };
type Row = { case_id: string; module: string; module_name: string; customer: string; submitted_at: string; current: string | null; current_label: string };
type Media = { count: number; total: number; error_count: number; errors: { line: number; text: string }[]; trailer_ok: boolean };
type Detail = Row & {
  payload: Record<string, unknown>;
  internal: Record<string, unknown>;
  nodes: Node[];
  mode: string;
  media?: Media | null;
  credit_note?: string;
  referral?: string | null;
  audit: { at: string; actor: string; action: string; detail: string }[];
};

async function call<T>(url: string, init?: RequestInit): Promise<T> {
  const r = await authFetch(url, init);
  const body = await r.json().catch(() => ({}));
  if (!r.ok) {
    const d = body.detail;
    throw new Error(typeof d === "object" && d ? d.detail : d || `HTTP ${r.status}`);
  }
  return body as T;
}

const json = (method: string, body?: unknown): RequestInit => ({
  method,
  headers: { "Content-Type": "application/json" },
  body: body === undefined ? undefined : JSON.stringify(body),
});

function Value({ v }: { v: unknown }) {
  if (v === null || v === undefined || v === "") return <span className="ik-muted">—</span>;
  if (Array.isArray(v)) {
    if (v.length === 0) return <span className="ik-muted">無</span>;
    if (typeof v[0] === "object") {
      const keys = Array.from(new Set(v.flatMap((x) => Object.keys(x as object))));
      return (
        <table className="ik-table">
          <thead><tr>{keys.map((k) => <th key={k}>{k}</th>)}</tr></thead>
          <tbody>{v.map((x, i) => <tr key={i}>{keys.map((k) => <td key={k}>{String((x as Record<string, unknown>)[k] ?? "")}</td>)}</tr>)}</tbody>
        </table>
      );
    }
    return <ul className="ik-list">{v.map((x, i) => <li key={i}><Value v={x} /></li>)}</ul>;
  }
  if (typeof v === "object") return <KV obj={v as Record<string, unknown>} />;
  return <span>{typeof v === "number" ? v.toLocaleString() : String(v)}</span>;
}

function KV({ obj }: { obj: Record<string, unknown> }) {
  return (
    <dl className="ik-kv">
      {Object.entries(obj).map(([k, v]) => (
        <div key={k}><dt>{k}</dt><dd><Value v={v} /></dd></div>
      ))}
    </dl>
  );
}

export default function IntakePage() {
  const [rows, setRows] = useState<Row[]>([]);
  const [sel, setSel] = useState<string>("");
  const [d, setD] = useState<Detail | null>(null);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const [mode, setMode] = useState("");

  const load = useCallback(async () => {
    try {
      const [r, m] = await Promise.all([call<Row[]>("/api/intake/cases"), call<{ mode: string }>("/api/intake/mode")]);
      setRows(r);
      setMode(m.mode);
      setErr("");
    } catch (e) {
      setErr((e as Error).message);
    }
  }, []);

  const open = useCallback(async (id: string) => {
    setSel(id);
    try {
      setD(await call<Detail>(`/api/intake/cases/${id}`));
    } catch (e) {
      setErr((e as Error).message);
    }
  }, []);

  useEffect(() => {
    load();
    const t = window.setInterval(load, 5000);
    return () => window.clearInterval(t);
  }, [load]);

  const act = async (f: () => Promise<unknown>) => {
    setBusy(true);
    try {
      await f();
      await load();
      if (sel) await open(sel);
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const internal = d ? Object.fromEntries(Object.entries(d.internal).filter(([k]) => k !== "媒體檔")) : {};

  return (
    <div className="ik-page">
      <div className="ik-bar">
        <strong>企業端收件</strong>
        <span className="ik-muted">銀行端節點：{mode === "intake" ? "後台人工推進" : mode === "external" ? "外部系統" : "自動逐站通過"}</span>
        <button className="ik-btn" disabled={busy} onClick={() => act(() => call("/api/intake/mode", json("PUT", { mode: mode === "intake" ? "auto" : "intake" })))}>
          切換為{mode === "intake" ? "自動通過" : "後台人工推進"}
        </button>
        <button className="ik-btn" disabled={busy} onClick={() => act(() => call("/api/intake/demo/trade-lc", json("POST")))}>新增示範進口開狀案件</button>
        {err && <span className="ik-err">{err}</span>}
      </div>
      <div className="ik-grid">
        <aside className="ik-left">
          {rows.length === 0 && <p className="ik-muted">尚無送件。客戶在企業端送出申請後會出現在這裡。</p>}
          {rows.map((r) => (
            <button key={r.case_id} className={`ik-row${r.case_id === sel ? " ik-row-on" : ""}`} onClick={() => open(r.case_id)}>
              <span className="ik-tag">{r.module_name}</span>
              <b>{r.customer || "（未提供名稱）"}</b>
              <small>{r.submitted_at}・{r.case_id}</small>
              <small>目前：{r.current_label}</small>
            </button>
          ))}
        </aside>
        <main className="ik-main">
          {!d && <p className="ik-muted">選擇左側案件查看明細。</p>}
          {d && (
            <>
              <h2>{d.module_name}・{d.customer || d.case_id}</h2>
              <ol className="ik-nodes">
                {d.nodes.map((n) => (
                  <li key={n.id} className={`ik-node ik-node-${n.status === "done" ? "done" : n.id === d.current ? "cur" : "todo"}`}>
                    <span>{n.label}</span>
                    {n.done_at && <small>{n.done_at}・{n.by}</small>}
                  </li>
                ))}
              </ol>
              <div className="ik-actions">
                <button className="ik-btn ik-btn-primary" disabled={busy || !d.current} onClick={() => act(() => call(`/api/intake/cases/${d.case_id}/advance`, json("POST")))}>
                  {d.current ? `推進到下一步（完成「${d.nodes.find((n) => n.id === d.current)?.label}」）` : "已全部完成"}
                </button>
              </div>

              {d.credit_note && (
                <section className="ik-box ik-credit">
                  <b>開狀額度屬授信</b>
                  <span>{d.credit_note}</span>
                  {d.referral ? (
                    <span className="ik-ok">已轉授信審查（流程 A 案件 {d.referral}）</span>
                  ) : (
                    <button className="ik-btn" disabled={busy} onClick={() => act(() => call(`/api/intake/cases/${d.case_id}/refer-credit`, json("POST")))}>轉授信審查</button>
                  )}
                </section>
              )}

              {d.media && (
                <section className="ik-box">
                  <h3>薪轉媒體檔（示範格式）</h3>
                  <div className="ik-stats">
                    <div><small>筆數</small><b>{d.media.count}</b></div>
                    <div><small>總金額</small><b>{d.media.total.toLocaleString()} 元</b></div>
                    <div className={d.media.error_count ? "ik-bad" : ""}><small>錯誤筆數</small><b>{d.media.error_count}</b></div>
                  </div>
                  {d.media.errors.length > 0 && <ul className="ik-list">{d.media.errors.map((e, i) => <li key={i}>第 {e.line} 列：{e.text}</li>)}</ul>}
                </section>
              )}

              <section className="ik-box">
                <h3>客戶送出的內容</h3>
                <KV obj={d.payload} />
              </section>

              {Object.keys(internal).length > 0 && (
                <section className="ik-box ik-internal">
                  <h3><span className="ik-tag ik-tag-internal">內部</span>內部欄位（客戶看不到）</h3>
                  <KV obj={internal} />
                </section>
              )}

              <section className="ik-box">
                <h3>稽核紀錄</h3>
                <ul className="ik-list">{d.audit.map((a, i) => <li key={i}>{a.at}・{a.actor}・{a.action}{a.detail ? `：${a.detail}` : ""}</li>)}</ul>
              </section>
            </>
          )}
        </main>
      </div>
    </div>
  );
}
