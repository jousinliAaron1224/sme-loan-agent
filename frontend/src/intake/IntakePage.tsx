/** 後台收件（交接 #2 #4 #5）：企業端送件 → 行員看案件、推進節點。API：/api/intake/*（要登入）。
 *  UI／UX 第五份（F-340、F-353）：打開自動選第一件（#/intake?case=IN-… 就選那件）；文件可預覽或開新分頁；
 *  清單每列只留主標題＋一個副標；名稱與文字經 displayText 過濾（F-349）；不放空白說明（F-348）。 */
import { useCallback, useEffect, useRef, useState } from "react";
import { authFetch } from "../api";
import { displayName, displayText } from "../lib/displayText";
import { parseHash } from "../router";
import "./intake.css";

type Node = { id: string; label: string; status: string; done_at: string; by: string };
type Row = { case_id: string; module: string; module_name: string; customer: string; submitted_at: string; current: string | null; current_label: string; referral?: string | null };
type Media = { count: number; total: number; error_count: number; errors: { line: number; text: string }[]; trailer_ok: boolean };
type DocFile = { name: string; file: string };
type Detail = Row & {
  payload: Record<string, unknown>;
  internal: Record<string, unknown>;
  nodes: Node[];
  mode: string;
  media?: Media | null;
  credit_note?: string;
  files?: DocFile[];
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

/** 企業貸款送件包（partner sme_loan.package）的英文鍵 → 中文；documents 在「文件」區顯示，不重複 */
const LABEL: Record<string, string> = {
  case_id: "申請編號", customer_id: "客戶編號", product_code: "申請方案", requested_amount: "申請金額（元）", tenor_months: "借款期間（月）",
  purpose: "資金用途", consent_jcic: "同意查詢聯徵", supplements: "補充文件", answers: "照會回覆", callback: "預約回電",
  name: "姓名", ratio: "持股比例", basis: "認定方式", status: "狀態", branch: "分行", date: "日期", time: "時間", who: "臨櫃人員",
  emp_no: "員工編號", id_no: "身分證字號", bank: "銀行", account: "帳號", amount: "金額（元）",
};
const VALUE: Record<string, string> = { received: "已收", missing: "缺件", low: "低", medium: "中", high: "高", true: "是", false: "否" };
const HIDE = new Set(["documents", "health"]);
const empty = (v: unknown) => v === null || v === undefined || v === "" || (Array.isArray(v) && v.length === 0) || (typeof v === "object" && !Array.isArray(v) && Object.keys(v as object).length === 0);

function Value({ v }: { v: unknown }) {
  if (empty(v)) return <span>—</span>;
  if (Array.isArray(v)) {
    if (typeof v[0] === "object") {
      const keys = Array.from(new Set(v.flatMap((x) => Object.keys(x as object))));
      return (
        <table className="ik-table">
          <thead><tr>{keys.map((k) => <th key={k}>{LABEL[k] ?? k}</th>)}</tr></thead>
          <tbody>{v.map((x, i) => <tr key={i}>{keys.map((k) => <td key={k}><Scalar v={(x as Record<string, unknown>)[k]} /></td>)}</tr>)}</tbody>
        </table>
      );
    }
    return <ul className="ik-list">{v.map((x, i) => <li key={i}><Value v={x} /></li>)}</ul>;
  }
  if (typeof v === "object") return <KV obj={v as Record<string, unknown>} />;
  return <Scalar v={v} />;
}

function Scalar({ v }: { v: unknown }) {
  if (v === null || v === undefined) return <>—</>;
  if (typeof v === "number") return <>{v.toLocaleString()}</>;
  const s = String(v);
  return <>{VALUE[s] ?? displayText(s)}</>;
}

function KV({ obj }: { obj: Record<string, unknown> }) {
  const entries = Object.entries(obj).filter(([k, v]) => !HIDE.has(k) && !empty(v));
  return (
    <dl className="ik-kv">
      {entries.map(([k, v]) => (
        <div key={k}><dt>{LABEL[k] ?? k}</dt><dd><Value v={v} /></dd></div>
      ))}
    </dl>
  );
}

type Health = { flow_light: string; flow_max: string; flows: { label: string; text: string }[] };

function HealthBox({ h }: { h: Health }) {
  const warn = h.flow_light !== "green";
  return (
    <section className="ik-box">
      <h3>財務勾稽<span className={warn ? "ik-warn" : "ik-ok"}>{warn ? "待確認" : "正常"}</span>{warn && <span>{h.flow_max}</span>}</h3>
      <div className="ik-stats">
        {h.flows.map((f) => <div key={f.label}>{f.label} <b>{f.text}</b></div>)}
      </div>
    </section>
  );
}

export default function IntakePage() {
  const [rows, setRows] = useState<Row[]>([]);
  const [sel, setSel] = useState<string>("");
  const [d, setD] = useState<Detail | null>(null);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const [mode, setMode] = useState("");
  const [doc, setDoc] = useState<{ file: string; url: string; png: boolean } | null>(null);
  const picked = useRef(false);

  const open = useCallback(async (id: string) => {
    setSel(id);
    setDoc((old) => {
      if (old) URL.revokeObjectURL(old.url);
      return null;
    });
    try {
      setD(await call<Detail>(`/api/intake/cases/${id}`));
    } catch (e) {
      setErr((e as Error).message);
    }
  }, []);

  const load = useCallback(async () => {
    try {
      const [r, m] = await Promise.all([call<Row[]>("/api/intake/cases"), call<{ mode: string }>("/api/intake/mode")]);
      setRows(r);
      setMode(m.mode);
      setErr("");
      if (!picked.current && r.length) {
        picked.current = true;
        const want = parseHash().params.case;
        open(r.some((x) => x.case_id === want) ? want : r[0].case_id);
      }
    } catch (e) {
      setErr((e as Error).message);
    }
  }, [open]);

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

  const fetchDoc = async (f: DocFile) => {
    const r = await authFetch(`/api/intake/cases/${d!.case_id}/files/${encodeURIComponent(f.file)}`);
    if (!r.ok) throw new Error("文件無法開啟");
    return URL.createObjectURL(await r.blob());
  };
  const preview = async (f: DocFile) => {
    try {
      const url = await fetchDoc(f);
      setDoc((old) => {
        if (old) URL.revokeObjectURL(old.url);
        return { file: f.file, url, png: f.file.endsWith(".png") };
      });
    } catch (e) {
      setErr((e as Error).message);
    }
  };
  const newTab = async (f: DocFile) => {
    const w = window.open("", "_blank");
    try {
      const url = await fetchDoc(f);
      if (w) w.location.href = url;
    } catch (e) {
      w?.close();
      setErr((e as Error).message);
    }
  };

  const internal = d ? Object.fromEntries(Object.entries(d.internal).filter(([k]) => k !== "媒體檔")) : {};
  const health = d?.module === "sme-loan" ? (d.payload.health as Health | undefined) : undefined;
  const curLabel = d?.nodes.find((n) => n.id === d.current)?.label;

  return (
    <div className="ik-page">
      <div className="ik-bar">
        <strong>企業端收件</strong>
        <span>銀行端節點：{mode === "intake" ? "後台人工推進" : mode === "external" ? "外部系統" : "自動逐站通過"}</span>
        <button className="ik-btn" disabled={busy} onClick={() => act(() => call("/api/intake/mode", json("PUT", { mode: mode === "intake" ? "auto" : "intake" })))}>
          切換為{mode === "intake" ? "自動通過" : "後台人工推進"}
        </button>
        <button className="ik-btn" disabled={busy} onClick={() => act(() => call("/api/intake/demo/trade-lc", json("POST")))}>{displayText("新增示範進口開狀案件")}</button>
        {err && <span className="ik-err">{err}</span>}
      </div>
      <div className="ik-grid">
        <aside className="ik-left">
          {rows.map((r) => (
            <button key={r.case_id} className={`ik-row${r.case_id === sel ? " ik-row-on" : ""}`} onClick={() => open(r.case_id)}>
              <b>{displayName(r.customer) || r.case_id}</b>
              <span className="ik-sub">{r.module_name}・{r.current ? r.current_label : "已完成"}・{r.submitted_at.slice(5, 10).replace("-", "/")}</span>
            </button>
          ))}
        </aside>
        <main className="ik-main">
          {d && (
            <>
              <div className="ik-head">
                <h2>{displayName(d.customer) || d.case_id}</h2>
                <span className="ik-sub">{d.module_name}・{d.case_id}・送件 {d.submitted_at.slice(0, 16)}</span>
              </div>
              <ol className="ik-nodes">
                {d.nodes.map((n) => (
                  <li key={n.id} className={`ik-node ik-node-${n.status === "done" ? "done" : n.id === d.current ? "cur" : "todo"}`}>
                    <span>{n.label}</span>
                    {n.done_at && <span className="ik-sub">{n.done_at.slice(5, 16)}・{n.by}</span>}
                  </li>
                ))}
              </ol>
              <div className="ik-actions">
                <button className="ik-btn ik-btn-primary" disabled={busy || !d.current}
                  onClick={() => window.confirm(`確定完成「${curLabel}」？`) && act(() => call(`/api/intake/cases/${d.case_id}/advance`, json("POST")))}>
                  {d.current ? `完成「${curLabel}」` : "已全部完成"}
                </button>
              </div>

              {d.files && d.files.length > 0 && (
                <section className="ik-box">
                  <h3>文件</h3>
                  <ul className="ik-files">
                    {d.files.map((f) => (
                      <li key={f.file} className={doc?.file === f.file ? "ik-file-on" : ""}>
                        <button className="ik-link" onClick={() => preview(f)}>{displayName(f.name)}</button>
                        <button className="ik-btn" onClick={() => newTab(f)}>新分頁開啟</button>
                      </li>
                    ))}
                  </ul>
                  {doc && (
                    <div className="ik-preview">
                      {doc.png ? <img src={doc.url} alt={doc.file} /> : <iframe src={doc.url} title={doc.file} />}
                    </div>
                  )}
                </section>
              )}

              {(d.credit_note || d.referral) && (
                <section className="ik-box ik-credit">
                  <b>{d.module === "trade-lc" ? "開狀額度屬授信" : "授信審查"}</b>
                  {d.referral ? (
                    <span className="ik-ok">已轉授信審查（{d.referral}）</span>
                  ) : (
                    <button className="ik-btn" disabled={busy}
                      onClick={() => window.confirm("確定轉授信審查？") && act(() => call(`/api/intake/cases/${d.case_id}/refer-credit`, json("POST")))}>轉授信審查</button>
                  )}
                </section>
              )}

              {health && <HealthBox h={health} />}

              {d.media && (
                <section className="ik-box">
                  <h3>薪轉媒體檔</h3>
                  <div className="ik-stats">
                    <div>筆數 <b>{d.media.count}</b></div>
                    <div>總金額 <b>{d.media.total.toLocaleString()} 元</b></div>
                    <div className={d.media.error_count ? "ik-bad" : ""}>錯誤筆數 <b>{d.media.error_count}</b></div>
                  </div>
                  {d.media.errors.length > 0 && <ul className="ik-list">{d.media.errors.map((e, i) => <li key={i}>第 {e.line} 列：{e.text}</li>)}</ul>}
                </section>
              )}

              <section className="ik-box">
                <h3>客戶送出的內容</h3>
                <KV obj={d.payload} />
              </section>

              {Object.values(internal).some((v) => !empty(v)) && (
                <section className="ik-box ik-internal">
                  <h3>內部欄位</h3>
                  <KV obj={internal} />
                </section>
              )}

              <details className="ik-box">
                <summary>稽核紀錄</summary>
                <ul className="ik-list">{d.audit.map((a, i) => <li key={i}>{a.at}・{a.actor}・{a.action}{a.detail ? `：${displayText(a.detail)}` : ""}</li>)}</ul>
              </details>
            </>
          )}
        </main>
      </div>
    </div>
  );
}
