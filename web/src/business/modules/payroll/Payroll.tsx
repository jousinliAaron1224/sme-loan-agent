// 薪資轉帳的工作頁元件（roster_table、payfile）。身分證字號與帳號由後端遮罩後才送到前端。
import { useState } from "react";
import type { Component } from "../../types";
import { Lamp, Txt } from "../../ui";
import { displayName, displayText } from "../../../lib/displayText";

type Send = (event: string, value?: Record<string, unknown>) => Promise<void>;
interface P { c: Component; send: Send; focus: string; live?: unknown }

interface Row { no: number; emp_no: string; name: string; id_no: string; bank: string; branch: string; account: string; amount: string; errors: string[] }
const FIX: Record<string, string> = { "身分證字號格式": "id_no", "帳號重複": "account", "帳號格式": "account", "金額異常": "amount", "銀行與分行代號格式": "bank" };

// ---------- roster_table：上傳、名單表格；檢核模式列出【待確認】並可直接修正 ----------
export function RosterTable({ c, send, focus }: P) {
  const d = c.data as { mode: "edit" | "check"; rows: Row[]; issues: { light: "yellow" | "green"; title: string; text: string }[]; loaded: boolean; locked: boolean };
  const check = d.mode === "check";
  return (
    <div className={focus === "rows" ? "roster hl" : "roster"} data-f="rows">
      {!check && !d.locked && <div className="row"><button className={d.loaded ? "btn" : "btn primary"} onClick={() => send("roster_upload")}>{d.loaded ? "重新上傳員工名單" : "上傳員工名單"}</button></div>}
      {check && <div className="issues">{d.issues.map((i) => (
        <div key={i.title} className={`issue ${i.light}`}><div className="grow"><b>【{i.light === "green" ? "正常" : "待確認"}】{displayText(i.title)}</b>{i.text && <div><Txt t={i.text} /></div>}</div></div>))}</div>}
      {d.rows.length > 0 && <div className="tablewrap"><table className="ff grid">
        <thead><tr><th>列</th><th>員工編號</th><th>姓名</th><th>身分證字號</th><th>銀行</th><th>分行</th><th>帳號</th><th>實發金額（萬元）</th></tr></thead>
        <tbody>{d.rows.map((r) => <RowView key={r.no} r={r} edit={check && !d.locked} send={send} />)}</tbody></table></div>}
    </div>
  );
}
function RowView({ r, edit, send }: { r: Row; edit: boolean; send: Send }) {
  const bad = new Set(r.errors.map((e) => FIX[e]).filter(Boolean));
  const cell = (key: string, shown: string) => {
    if (!edit || !bad.has(key)) return <td className={bad.has(key) ? "bad-cell" : ""}>{shown}</td>;
    return <td className="bad-cell"><Fix shown={shown} onSave={(v) => send("roster_fix", { no: r.no, key, value: key === "amount" ? Number(v) * 10000 : v })} /></td>;
  };
  return (
    <tr className={r.errors.length ? "bad-row" : ""}>
      <td>{r.no}</td><td>{r.emp_no}</td><td>{displayName(r.name)}</td>{cell("id_no", r.id_no)}{cell("bank", r.bank)}<td>{r.branch}</td>{cell("account", r.account)}{cell("amount", r.amount)}
    </tr>
  );
}
function Fix({ shown, onSave }: { shown: string; onSave: (v: string) => void }) {
  const [v, set] = useState("");
  return <input aria-label="修正" placeholder={shown} value={v} onChange={(e) => set(e.target.value)}
    onBlur={() => { if (v.trim()) { onSave(v.trim()); set(""); } }} onKeyDown={(e) => { if (e.key === "Enter" && !e.nativeEvent.isComposing) e.currentTarget.blur(); }} />;
}

// ---------- payfile：首次撥薪檔核對與預覽 ----------
export function PayFile({ c }: P) {
  const d = c.data as { rows: [string, string][]; ok: boolean; preview: string[]; download: string };
  return (
    <div className="calc">
      <dl className="nums big">{d.rows.map(([k, v]) => <div key={k}><dt>{k}</dt><dd><Txt t={v} /></dd></div>)}</dl>
      <div className="row"><Lamp l={d.ok ? "green" : "yellow"} /><span>{d.ok ? "筆數與金額與員工名單相符" : "員工名單尚有待確認項目"}</span></div>
      {d.preview.length > 0 && <pre className="media">{d.preview.join("\n")}</pre>}
      {d.download && <div className="row"><a className="btn" href={d.download} download>下載撥薪檔</a></div>}
    </div>
  );
}
