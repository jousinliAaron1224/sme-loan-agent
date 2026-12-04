// 複製自 web/src/business/components/Panels.tsx 的工作頁元件（VIEWS：form／choice／lights／cards／slider／calc_card／qa…），改了什麼：
// 拿掉企業端專用（BaForm、Booking、UboTable、估算 API、Evidence 出處）；資料格式改成後台版（見 docs/guided-module-howto.md）；
// 新增 checklist、finding、doc_preview；class 加 g- 前綴、用後台色票。白名單 = 第 6.5 節，其他類型不畫、console 記一筆。
// 鐵律 35：這些元件只送 field／select／answer／accept／reject，後端不呼叫模型。
// 第五份（F-348／F-349）：不畫彩色小圓點、不寫「不能往下」、不貼黃色原文框、數字下方不放解釋小字、QA 不放嚴重度標籤；
// 顯示的文字都經過 lib/displayText（送回後端的值用原文）。cards 支援 fold／badge／disabled＋data.select_label；
// lights 支援 detail＋action（點開才看）；finding 支援 data.bulk_label（送 accept {key: "__all__"}）。
import { useState, type ReactElement } from "react";
import { displayBody, displayName, displayText } from "../lib/displayText";
import type { Component, GuidedEvent, Send } from "./types";

type V = (p: { c: Component; send: Send; hot: boolean; busy?: boolean }) => ReactElement | null;
/** 第五份 F-348：狀態只用一個中文詞，不畫彩色小圓點；「不能往下」不再出現（紅、黃都寫「要處理」，紅字） */
const STATUS: Record<string, string> = { green: "正常", yellow: "要處理", red: "要處理" };
const Status = ({ light }: { light?: string }) =>
  light && STATUS[light] ? <span className={`g-status ${light === "green" ? "ok" : "todo"}`}>{STATUS[light]}</span> : null;
/** 「分數 70 分」：標籤與數值同一行；key 是空字串時只顯示值 */
const Num = ({ k, v }: { k: string; v: string }) => (
  <span className="g-num">
    {k && <span>{displayText(k)}</span>}
    <b>{displayText(v)}</b>
  </span>
);

const Form: V = ({ c, send, hot }) => (
  <div className="g-form">
    {(c.data.fields ?? []).map((f: { key: string; label: string; value: string; options?: string[]; ai?: boolean }) => (
      <label key={f.key} className={`${f.ai ? "ai" : ""}${hot ? " hot" : ""}`} data-f={f.key}>
        {displayText(f.label)}
        {f.options ? (
          <select value={f.value ?? ""} onChange={(e) => send("field", { component_id: c.id, field: f.key, value: e.target.value })}>
            <option value="" />
            {f.options.map((o) => (
              <option key={o} value={o}>{displayText(o)}</option>
            ))}
          </select>
        ) : (
          <input defaultValue={f.value ?? ""} onBlur={(e) => e.target.value !== (f.value ?? "") && send("field", { component_id: c.id, field: f.key, value: e.target.value })} />
        )}
      </label>
    ))}
  </div>
);

const Choice: V = ({ c, send }) => {
  const val: string[] = Array.isArray(c.data.value) ? c.data.value : c.data.value ? [c.data.value] : [];
  return (
    <div className="g-choice">
      {c.data.label && <span className="g-label">{displayText(c.data.label)}</span>}
      <div className="g-chips">
        {(c.data.options ?? []).map((o: string) => {
          const on = val.includes(o);
          const next = c.data.multi ? (on ? val.filter((x) => x !== o) : [...val, o]) : o;
          return (
            <button key={o} type="button" className={`g-chip${on ? " on" : ""}`} onClick={() => send("select", { component_id: c.id, key: c.data.key, value: next })}>
              {displayText(o)}
            </button>
          );
        })}
      </div>
    </div>
  );
};

type LightItem = { label: string; light: string; text?: string; detail?: string; action?: { label: string; event: GuidedEvent; value?: Record<string, unknown> } };
/** 第五份：每項只有「狀態詞＋項目名稱」；text 不平鋪；有 detail 的可點開（detail＋action 按鈕），同時只展開一項 */
const Lights: V = ({ c, send, busy }) => {
  const [open, setOpen] = useState<number | null>(null);
  return (
    <ul className="g-lights">
      {(c.data.items ?? []).map((it: LightItem, i: number) => {
        const can = !!it.detail;
        const on = can && open === i;
        return (
          <li key={i} className={can ? "fold" : ""}>
            <div className="g-light-h" onClick={can ? () => setOpen(on ? null : i) : undefined} role={can ? "button" : undefined} aria-expanded={can ? on : undefined}>
              <Status light={it.light} />
              <b>{displayText(it.label)}</b>
              {can && <i className="g-caret">{on ? "▾" : "▸"}</i>}
            </div>
            {on && (
              <div className="g-light-b">
                <p>{displayText(it.detail)}</p>
                {it.action && (
                  <button type="button" className="g-btn" disabled={busy} onClick={() => send(it.action!.event, it.action!.value ?? {})}>
                    {displayText(it.action.label)}
                  </button>
                )}
              </div>
            )}
          </li>
        );
      })}
    </ul>
  );
};

type CardItem = { id: string; title: string; lines?: string[]; nums?: [string, string][]; light?: string; fold?: boolean; badge?: string; disabled?: boolean };
/** 一般卡片：點了就選取。fold 卡片（第五份 4.7）：平常只有標題＋數字，點了展開（同時只展開一張），展開後才有內文與「選取」按鈕（data.select_label） */
const Cards: V = ({ c, send, busy }) => {
  const [open, setOpen] = useState<string | null>(null);
  const isSel = (id: string) => c.data.value === id || (Array.isArray(c.data.value) && c.data.value.includes(id));
  return (
    <div className="g-cards">
      {(c.data.items ?? []).map((it: CardItem) => {
        const sel = isSel(it.id);
        const head = (
          <h4>
            {displayText(it.title)}
            {it.badge && <span className="g-badge">{displayText(it.badge)}</span>}
            {it.light && it.light !== "green" && <Status light={it.light} />}
            {it.fold && <i className="g-caret">{open === it.id ? "▾" : "▸"}</i>}
          </h4>
        );
        const nums = it.nums && it.nums.length > 0 && (
          <div className="g-nums-line">
            {it.nums.map(([k, v], i) => (
              <Num key={`${k}-${i}`} k={k} v={v} />
            ))}
          </div>
        );
        if (it.fold) {
          const on = open === it.id;
          return (
            <div key={it.id} className={`g-card fold${sel ? " sel" : ""}${on ? " open" : ""}`}>
              <div className="g-card-h" role="button" aria-expanded={on} onClick={() => setOpen(on ? null : it.id)}>
                {head}
                {nums}
              </div>
              {on && (
                <>
                  {it.lines?.map((l, i) => (
                    <p key={i} className="g-card-body">{displayText(l)}</p>
                  ))}
                  {c.data.select_label && !it.disabled && (
                    <div className="g-row">
                      <span className="g-grow" />
                      <button type="button" className="g-btn primary" disabled={busy || sel} onClick={() => send("select", { component_id: c.id, value: it.id })}>
                        {displayText(c.data.select_label)}
                      </button>
                    </div>
                  )}
                </>
              )}
            </div>
          );
        }
        return (
          <button key={it.id} type="button" className={`g-card${sel ? " sel" : ""}`} disabled={it.disabled} onClick={() => send("select", { component_id: c.id, value: it.id })}>
            {head}
            {nums}
            {it.lines?.map((l, i) => (
              <p key={i} className="g-card-body">{displayText(l)}</p>
            ))}
          </button>
        );
      })}
    </div>
  );
};

const Slider: V = ({ c, send }) => {
  const d = c.data;
  const [v, setV] = useState<number>(d.value);
  const pct = ((v - d.min) / (d.max - d.min || 1)) * 100;
  return (
    <div className="g-slider">
      <div className="g-row">
        <span className="g-label">{displayText(d.label)}</span>
        <b>{v.toLocaleString()}{d.unit ?? ""}</b>
        {d.ref != null && <span className="g-label">參考 {Number(d.ref).toLocaleString()}{d.unit ?? ""}</span>}
      </div>
      <input type="range" min={d.min} max={d.max} step={d.step ?? 1} value={v} style={{ ["--p" as string]: `${pct}%` }}
        onChange={(e) => setV(Number(e.target.value))}
        onPointerUp={() => v !== d.value && send("field", { component_id: c.id, field: d.key, value: v })}
        onKeyUp={() => v !== d.value && send("field", { component_id: c.id, field: d.key, value: v })} />
    </div>
  );
};

/** 第五份 F-348：「標籤 數值」同一行；數字下方的解釋小字（note）不顯示 */
const Calc: V = ({ c }) => (
  <div className="g-calc g-nums-line">
    {(c.data.items ?? []).map(([k, v]: [string, string, string?], i: number) => (
      <Num key={`${k}-${i}`} k={k} v={v} />
    ))}
  </div>
);

const CHECK: Record<string, string> = { ok: "✓", missing: "缺", expired: "過期" };
const Checklist: V = ({ c }) => (
  <ul className="g-check">
    {(c.data.items ?? []).map((it: { label: string; status: string; note?: string }, i: number) => (
      <li key={i} className={it.status}>
        <span className="g-tick">{CHECK[it.status] ?? it.status}</span>
        <span>{displayText(it.label)}</span>
        {it.note && <span className="g-label">{displayText(it.note)}</span>}
      </li>
    ))}
  </ul>
);

const Qa: V = ({ c, send }) => (
  <div className="g-qas">
    {(c.data.items ?? []).map((q: { key: string; question: string; choices?: string[]; answer?: string; tag?: string }) => (
      <QaItem key={q.key} q={q} onAnswer={(value) => send("answer", { component_id: c.id, key: q.key, value })} />
    ))}
  </div>
);

function QaItem({ q, onAnswer }: { q: { key: string; question: string; choices?: string[]; answer?: string; tag?: string }; onAnswer: (v: string) => void }) {
  const [own, setOwn] = useState("");
  return (
    <div className={`g-qa${q.answer ? " done" : ""}`}>
      <span className="g-tick">{q.answer ? "✓" : ""}</span>
      <div className="g-grow">
        <p>
          {displayText(q.question)}
        </p>
        <div className="g-chips">
          {(q.choices ?? []).map((o) => (
            <button key={o} type="button" className={`g-chip${q.answer === o ? " on" : ""}`} onClick={() => onAnswer(o)}>
              {displayText(o)}
            </button>
          ))}
        </div>
        <div className="g-row">
          <input placeholder="自行填寫" value={own} onChange={(e) => setOwn(e.target.value)} />
          <button type="button" className="g-btn" disabled={!own.trim()} onClick={() => { onAnswer(own.trim()); setOwn(""); }}>
            填入
          </button>
        </div>
        {q.answer && !(q.choices ?? []).includes(q.answer) && <p className="g-label">已填：{displayText(q.answer)}</p>}
      </div>
    </div>
  );
}

/** 第五份：不畫燈號、不貼黃色原文框（中間文件已標色）；data.bulk_label 有值 → 上方「全部採用建議」，送 accept {key: "__all__"} */
const Finding: V = ({ c, send, busy }) => {
  const d = c.data;
  const actions: string[] = d.actions ?? ["接受建議改法", "改寫", "不採用"];
  return (
    <div className="g-finding">
      {d.bulk_label && (
        <div className="g-row">
          <span className="g-grow" />
          <button type="button" className="g-btn" disabled={busy} onClick={() => send("accept", { component_id: c.id, key: "__all__" })}>
            {displayText(d.bulk_label)}
          </button>
        </div>
      )}
      {d.total ? <span className="g-label">第 {d.index}／{d.total} 項</span> : null}
      <h4>{displayText(d.title)}</h4>
      {d.suggestion && (
        <div>
          <span className="g-label">建議改法</span>
          <p>{displayText(d.suggestion)}</p>
        </div>
      )}
      <div className="g-chips">
        {actions.map((a, i) => (
          <button key={a} type="button" className={`g-chip${d.decision === a ? " on" : ""}`}
            onClick={() => send(i === 0 ? "accept" : "reject", { component_id: c.id, key: d.key, value: a })}>
            {displayText(a)}
          </button>
        ))}
      </div>
    </div>
  );
};

const DocPreview: V = ({ c, send }) => (
  <div className="g-doc">
    {c.data.title && <h3>{displayName(c.data.title)}</h3>}
    {(c.data.sections ?? []).map((s: { key: string; heading: string; body: string }) => (
      <section key={s.key}>
        <h4>{displayText(s.heading)}</h4>
        {c.data.editable ? (
          <textarea defaultValue={s.body} rows={Math.min(12, s.body.split("\n").length + 1)}
            onBlur={(e) => e.target.value !== s.body && send("field", { component_id: c.id, field: s.key, value: e.target.value })} />
        ) : (
          <p>{displayBody(s.body)}</p>
        )}
      </section>
    ))}
  </div>
);

export const VIEWS: Record<string, V> = {
  form: Form, choice: Choice, lights: Lights, cards: Cards, slider: Slider, calc_card: Calc,
  checklist: Checklist, qa: Qa, finding: Finding, doc_preview: DocPreview,
};

export function ComponentList({ items, send, focus, busy }: { items: Component[]; send: Send; focus?: string; busy?: boolean }) {
  return (
    <>
      {items.map((c) => {
        const View = VIEWS[c.type];
        if (!View) {
          console.warn("guided: 不在白名單的元件類型", c.type);
          return null;
        }
        return <View key={c.id} c={c} send={send} hot={focus === c.id} busy={busy} />;
      })}
    </>
  );
}
