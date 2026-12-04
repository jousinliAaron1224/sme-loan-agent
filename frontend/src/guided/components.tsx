// 複製自 web/src/business/components/Panels.tsx 的工作頁元件（VIEWS：form／choice／lights／cards／slider／calc_card／qa…），改了什麼：
// 拿掉企業端專用（BaForm、Booking、UboTable、估算 API、Evidence 出處）；資料格式改成後台版（見 docs/guided-module-howto.md）；
// 新增 checklist、finding、doc_preview；class 加 g- 前綴、用後台色票。白名單 = 第 6.5 節，其他類型不畫、console 記一筆。
// 鐵律 35（變更文件寫 35）：這些元件只送 field／select／answer／accept／reject，後端不呼叫模型。
import { useState, type ReactElement } from "react";
import type { Component, Send } from "./types";

type V = (p: { c: Component; send: Send; hot: boolean }) => ReactElement | null;
const LIGHT: Record<string, string> = { green: "正常", yellow: "要處理", red: "不能往下" };

const Form: V = ({ c, send, hot }) => (
  <div className="g-form">
    {(c.data.fields ?? []).map((f: { key: string; label: string; value: string; options?: string[]; ai?: boolean }) => (
      <label key={f.key} className={`${f.ai ? "ai" : ""}${hot ? " hot" : ""}`} data-f={f.key}>
        {f.label}
        {f.options ? (
          <select value={f.value ?? ""} onChange={(e) => send("field", { component_id: c.id, field: f.key, value: e.target.value })}>
            <option value="" />
            {f.options.map((o) => (
              <option key={o}>{o}</option>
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
      {c.data.label && <span className="g-sub">{c.data.label}</span>}
      <div className="g-chips">
        {(c.data.options ?? []).map((o: string) => {
          const on = val.includes(o);
          const next = c.data.multi ? (on ? val.filter((x) => x !== o) : [...val, o]) : o;
          return (
            <button key={o} type="button" className={`g-chip${on ? " on" : ""}`} onClick={() => send("select", { component_id: c.id, key: c.data.key, value: next })}>
              {o}
            </button>
          );
        })}
      </div>
    </div>
  );
};

const Lights: V = ({ c }) => (
  <ul className="g-lights">
    {(c.data.items ?? []).map((it: { label: string; light: string; text?: string }, i: number) => (
      <li key={i}>
        <span className={`g-lamp ${it.light}`}>
          <i />
          {LIGHT[it.light] ?? ""}
        </span>
        <b>{it.label}</b>
        {it.text && <span className="g-sub">{it.text}</span>}
      </li>
    ))}
  </ul>
);

const Cards: V = ({ c, send }) => (
  <div className="g-cards">
    {(c.data.items ?? []).map((it: { id: string; title: string; lines?: string[]; nums?: [string, string][]; light?: string }) => {
      const sel = c.data.value === it.id || (Array.isArray(c.data.value) && c.data.value.includes(it.id));
      return (
        <button key={it.id} type="button" className={`g-card${sel ? " sel" : ""}`} onClick={() => send("select", { component_id: c.id, value: it.id })}>
          <h4>
            {it.title}
            {it.light && <span className={`g-lamp ${it.light}`}><i /></span>}
          </h4>
          {it.nums && (
            <dl className="g-nums">
              {it.nums.map(([k, v]) => (
                <div key={k}>
                  <dt>{k}</dt>
                  <dd>{v}</dd>
                </div>
              ))}
            </dl>
          )}
          {it.lines?.map((l, i) => (
            <p key={i} className="g-sub">{l}</p>
          ))}
        </button>
      );
    })}
  </div>
);

const Slider: V = ({ c, send }) => {
  const d = c.data;
  const [v, setV] = useState<number>(d.value);
  const pct = ((v - d.min) / (d.max - d.min || 1)) * 100;
  return (
    <div className="g-slider">
      <div className="g-row">
        <span className="g-sub">{d.label}</span>
        <b>{v.toLocaleString()}{d.unit ?? ""}</b>
        {d.ref != null && <span className="g-sub">參考 {Number(d.ref).toLocaleString()}{d.unit ?? ""}</span>}
      </div>
      <input type="range" min={d.min} max={d.max} step={d.step ?? 1} value={v} style={{ ["--p" as string]: `${pct}%` }}
        onChange={(e) => setV(Number(e.target.value))}
        onPointerUp={() => v !== d.value && send("field", { component_id: c.id, field: d.key, value: v })}
        onKeyUp={() => v !== d.value && send("field", { component_id: c.id, field: d.key, value: v })} />
    </div>
  );
};

const Calc: V = ({ c }) => (
  <dl className="g-nums g-calc">
    {(c.data.items ?? []).map(([k, v, note]: [string, string, string?]) => (
      <div key={k}>
        <dt>{k}</dt>
        <dd>{v}</dd>
        {note && <small className="g-sub">{note}</small>}
      </div>
    ))}
  </dl>
);

const CHECK: Record<string, string> = { ok: "✓", missing: "缺", expired: "過期" };
const Checklist: V = ({ c }) => (
  <ul className="g-check">
    {(c.data.items ?? []).map((it: { label: string; status: string; note?: string }, i: number) => (
      <li key={i} className={it.status}>
        <span className="g-tick">{CHECK[it.status] ?? it.status}</span>
        <span>{it.label}</span>
        {it.note && <span className="g-sub">{it.note}</span>}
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
          {q.question}
          {q.tag && <span className="g-tag">{q.tag}</span>}
        </p>
        <div className="g-chips">
          {(q.choices ?? []).map((o) => (
            <button key={o} type="button" className={`g-chip${q.answer === o ? " on" : ""}`} onClick={() => onAnswer(o)}>
              {o}
            </button>
          ))}
        </div>
        <div className="g-row">
          <input placeholder="自行填寫" value={own} onChange={(e) => setOwn(e.target.value)} />
          <button type="button" className="g-btn" disabled={!own.trim()} onClick={() => { onAnswer(own.trim()); setOwn(""); }}>
            填入
          </button>
        </div>
        {q.answer && !(q.choices ?? []).includes(q.answer) && <p className="g-sub">已填：{q.answer}</p>}
      </div>
    </div>
  );
}

const Finding: V = ({ c, send }) => {
  const d = c.data;
  const actions: string[] = d.actions ?? ["接受建議改法", "改寫", "不採用"];
  return (
    <div className="g-finding">
      {d.total ? <span className="g-sub">第 {d.index}／{d.total} 項</span> : null}
      <h4>
        {d.light && <span className={`g-lamp ${d.light}`}><i />{LIGHT[d.light] ?? ""}</span>}
        {d.title}
      </h4>
      {d.quote && <blockquote>{d.quote}</blockquote>}
      {d.suggestion && <p>建議改法：{d.suggestion}</p>}
      <div className="g-chips">
        {actions.map((a, i) => (
          <button key={a} type="button" className={`g-chip${d.decision === a ? " on" : ""}`}
            onClick={() => send(i === 0 ? "accept" : "reject", { component_id: c.id, key: d.key, value: a })}>
            {a}
          </button>
        ))}
      </div>
    </div>
  );
};

const DocPreview: V = ({ c, send }) => (
  <div className="g-doc">
    {c.data.title && <h3>{c.data.title}</h3>}
    {(c.data.sections ?? []).map((s: { key: string; heading: string; body: string }) => (
      <section key={s.key}>
        <h4>{s.heading}</h4>
        {c.data.editable ? (
          <textarea defaultValue={s.body} rows={Math.min(12, s.body.split("\n").length + 1)}
            onBlur={(e) => e.target.value !== s.body && send("field", { component_id: c.id, field: s.key, value: e.target.value })} />
        ) : (
          <p>{s.body}</p>
        )}
      </section>
    ))}
  </div>
);

export const VIEWS: Record<string, V> = {
  form: Form, choice: Choice, lights: Lights, cards: Cards, slider: Slider, calc_card: Calc,
  checklist: Checklist, qa: Qa, finding: Finding, doc_preview: DocPreview,
};

export function ComponentList({ items, send, focus }: { items: Component[]; send: Send; focus?: string }) {
  return (
    <>
      {items.map((c) => {
        const View = VIEWS[c.type];
        if (!View) {
          console.warn("guided: 不在白名單的元件類型", c.type);
          return null;
        }
        return <View key={c.id} c={c} send={send} hot={focus === c.id} />;
      })}
    </>
  );
}
