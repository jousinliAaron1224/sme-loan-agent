// 進口開狀的工作頁元件（lc_check）：輸入規定結果、條件一致性、應提示單據勾選、保證金試算。資料由後端 hydrate。
import type { Component } from "../../types";
import { Fold, Txt } from "../../ui";
import { displayText } from "../../../lib/displayText";

type Send = (event: string, value?: Record<string, unknown>) => Promise<void>;
interface P { c: Component; send: Send; focus: string; live?: unknown }
interface Item { light: "green" | "yellow"; title: string; text: string; rule: string }

export function LcCheck({ c, send }: P) {
  const d = c.data as { mode: string; items: Item[]; rows: [string, string][]; docs: { key: string; label: string; copies: number; on: boolean }[]; lines: string[]; locked: boolean };
  return (
    <div className="lc-check">
      {d.docs.length > 0 && <div className="lc-docs">{d.docs.map((x) => (
        <label key={x.key} className={x.on ? "lc-doc on" : "lc-doc"}>
          <input type="checkbox" checked={x.on} disabled={d.locked} onChange={() => send("lc_doc", { key: x.key })} />
          <span className="grow">{displayText(x.label)}</span><span className="sub">{x.copies} 份</span>
        </label>))}</div>}
      {d.rows.length > 0 && <dl className="nums big">{d.rows.map(([k, v]) => <div key={k}><dt>{k}</dt><dd><Txt t={v} /></dd></div>)}</dl>}
      {d.lines.map((l) => <p key={l}><Txt t={l} /></p>)}
      {d.items.length > 0 && <div className="issues">{d.items.map((i) => (
        <div key={i.title} className={`issue ${i.light}`}><div className="grow">
          <b>【{i.light === "green" ? "正常" : "待確認"}】{displayText(i.title)}</b><div><Txt t={i.text} /></div>
          <Fold><span>{displayText(i.rule)}</span></Fold>
        </div></div>))}</div>}
    </div>
  );
}
