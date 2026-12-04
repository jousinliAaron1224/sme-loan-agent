// 中欄 ①目標 ②客群 ③名單（結果是卡片、字少；數字全部來自程式）
import { useEffect, useState } from "react";
import type { Bucket, Campaign, CampaignGoal, ExcludedRow, Opportunity, ProductOption, SegmentCondition } from "./types";
import { CHANNEL_LABEL, FIELD_DEFS, OBJECTIVES, condLabel, num, parseValue, valueText } from "./labels";

// ---------- ① 目標 ----------
export function GoalStep({
  campaign,
  products,
  opportunity,
  editable,
  busy,
  onSave,
}: {
  campaign: Campaign;
  products: ProductOption[];
  opportunity?: Opportunity;
  editable: boolean;
  busy: boolean;
  onSave: (goal: Partial<CampaignGoal>) => void;
}) {
  const g = campaign.goal;
  const [form, setForm] = useState(g);
  useEffect(() => {
    setForm(campaign.goal);
  }, [campaign.campaign_id, campaign.goal]);
  const opts = products.some((p) => p.product_id === g.product_id) || !g.product_id
    ? products
    : [{ product_id: g.product_id, name: g.product_name, rr: g.product_rr, type: "" }, ...products];
  const dirty = JSON.stringify(form) !== JSON.stringify(g);
  return (
    <div className="mk-card">
      <h3 className="mk-card-h">① 目標</h3>
      {opportunity && (
        <div className="mk-from-op">
          來自商機 <b>{opportunity.opportunity_id} {opportunity.title}</b>・{num(opportunity.count)} 人
        </div>
      )}
      <div className="mk-form">
        <label>
          商品
          <select value={form.product_id} disabled={!editable} onChange={(e) => setForm({ ...form, product_id: e.target.value })}>
            <option value="">（不推商品）</option>
            {opts.map((p) => (
              <option key={p.product_id} value={p.product_id}>
                {p.product_id} {p.name}（RR{p.rr}）
              </option>
            ))}
          </select>
        </label>
        <label>
          目的
          <select value={form.objective} disabled={!editable} onChange={(e) => setForm({ ...form, objective: e.target.value as CampaignGoal["objective"] })}>
            {OBJECTIVES.map((o) => (
              <option key={o.value} value={o.value}>
                {o.label}
              </option>
            ))}
          </select>
        </label>
        <label>
          預算（萬）
          <input type="number" min={0} step={1} value={Math.round(form.budget / 10000)} disabled={!editable}
            onChange={(e) => setForm({ ...form, budget: Number(e.target.value) * 10000 })} />
        </label>
        <label>
          期間
          <span className="mk-range">
            <input type="date" value={form.start} disabled={!editable} onChange={(e) => setForm({ ...form, start: e.target.value })} />
            ～
            <input type="date" value={form.end} disabled={!editable} onChange={(e) => setForm({ ...form, end: e.target.value })} />
          </span>
        </label>
      </div>
      {editable && (
        <div className="mk-row-end">
          <button className="mk-btn" disabled={busy || !dirty} onClick={() => onSave(form)}>
            儲存目標
          </button>
        </div>
      )}
    </div>
  );
}

// ---------- ② 客群 ----------
function Bars({ title, data }: { title: string; data: Bucket[] }) {
  const max = Math.max(1, ...data.map((d) => d.count));
  return (
    <div className="mk-bars">
      <div className="mk-bars-t">{title}</div>
      {data.map((d) => (
        <div key={d.label} className="mk-bar">
          <span className="mk-bar-l">{d.label}</span>
          <span className="mk-bar-t">
            <i style={{ width: `${(d.count / max) * 100}%` }} />
          </span>
          <span className="mk-bar-v">{num(d.count)}</span>
        </div>
      ))}
    </div>
  );
}

export function SegmentStep({
  campaign,
  editable,
  busy,
  onChange,
}: {
  campaign: Campaign;
  editable: boolean;
  busy: boolean;
  onChange: (conditions: SegmentCondition[]) => void;
}) {
  const seg = campaign.segment;
  const conds = seg?.conditions ?? [];
  const [editing, setEditing] = useState<number | null>(null);
  const [text, setText] = useState("");
  const [adding, setAdding] = useState("");
  const [addText, setAddText] = useState("");

  const startEdit = (i: number) => {
    setEditing(i);
    setText(valueText(conds[i].value));
  };
  const commitEdit = () => {
    if (editing === null) return;
    const c = conds[editing];
    const next = conds.map((x, j) => (j === editing ? { field: c.field, op: c.op, value: parseValue(c.op, text) } : x));
    setEditing(null);
    onChange(next);
  };
  const addDef = FIELD_DEFS.find((f) => f.field === adding);

  return (
    <div className="mk-card">
      <h3 className="mk-card-h">② 客群</h3>
      <div className="mk-seg">
        <div className="mk-seg-left">
          <div className="mk-chips">
            {conds.length === 0 && <span className="mk-muted">還沒有條件。按「AI 產生企劃」讓 AI 提，或自己加。</span>}
            {conds.map((c, i) =>
              editing === i ? (
                <span key={i} className="mk-chip mk-chip-edit">
                  {FIELD_DEFS.find((f) => f.field === c.field)?.label ?? c.field}
                  <input autoFocus value={text} onChange={(e) => setText(e.target.value)}
                    onKeyDown={(e) => { if (e.key === "Enter") commitEdit(); if (e.key === "Escape") setEditing(null); }} />
                  <button className="mk-chip-x" onClick={commitEdit} aria-label="套用">✓</button>
                </span>
              ) : (
                <span key={i} className="mk-chip">
                  <button className="mk-chip-t" disabled={!editable || busy} onClick={() => startEdit(i)} title={editable ? "點一下改數值" : undefined}>
                    {condLabel(c)}
                  </button>
                  {editable && (
                    <button className="mk-chip-x" disabled={busy} aria-label={`刪除 ${condLabel(c)}`} onClick={() => onChange(conds.filter((_, j) => j !== i))}>
                      ×
                    </button>
                  )}
                </span>
              ),
            )}
          </div>
          {editable && (
            <div className="mk-add">
              <select value={adding} disabled={busy} onChange={(e) => { setAdding(e.target.value); setAddText(FIELD_DEFS.find((f) => f.field === e.target.value)?.hint ?? ""); }}>
                <option value="">＋ 加條件</option>
                {FIELD_DEFS.filter((f) => !conds.some((c) => c.field === f.field)).map((f) => (
                  <option key={f.field} value={f.field}>
                    {f.label}
                  </option>
                ))}
              </select>
              {addDef && (
                <>
                  <span className="mk-muted">{addDef.op === "between" ? "從,到" : addDef.op === "in" ? "可多選，用逗號分開" : addDef.op}</span>
                  <input value={addText} onChange={(e) => setAddText(e.target.value)} />
                  <button className="mk-btn mk-btn-sm" disabled={busy || !addText.trim()}
                    onClick={() => { onChange([...conds, { field: addDef.field, op: addDef.op, value: parseValue(addDef.op, addText) }]); setAdding(""); }}>
                    加入
                  </button>
                </>
              )}
            </div>
          )}
          <p className="mk-note">AI 只能提條件，人數由程式算。</p>
        </div>
        <div className="mk-seg-right">
          <div className="mk-big">
            {seg ? num(seg.count) : "—"}
            <small> 人符合</small>
          </div>
          {seg && (
            <>
              <Bars title="年齡" data={seg.profile.age} />
              <Bars title="資產" data={seg.profile.aum} />
              <Bars title="風險屬性" data={seg.profile.risk} />
            </>
          )}
        </div>
      </div>
    </div>
  );
}

// ---------- ③ 名單 ----------
function ExcludedList({ rows, editable, busy, onAddBack }: { rows: ExcludedRow[]; editable: boolean; busy: boolean; onAddBack: (id: string, reason: string) => void }) {
  const [open, setOpen] = useState<string | null>(null);
  const [reason, setReason] = useState("");
  return (
    <table className="mk-table">
      <thead>
        <tr>
          <th>客戶</th>
          <th>理專</th>
          <th>原因</th>
          <th />
        </tr>
      </thead>
      <tbody>
        {rows.map((r) => (
          <tr key={r.customer_id}>
            <td>{r.masked_name}</td>
            <td>{r.advisor_name}</td>
            <td>
              <span className="mk-rule">{r.rule_id}</span> {r.reason}
            </td>
            <td className="mk-td-act">
              {!r.can_add_back ? (
                <span className="mk-lock" title="這條規則不能手動加回（鐵律 23）">🔒 不能加回</span>
              ) : !editable ? null : open === r.customer_id ? (
                <span className="mk-addback">
                  <input autoFocus placeholder="加回理由（必填）" value={reason} onChange={(e) => setReason(e.target.value)} />
                  <button className="mk-btn mk-btn-sm" disabled={busy || !reason.trim()} onClick={() => { onAddBack(r.customer_id, reason); setOpen(null); setReason(""); }}>
                    加回
                  </button>
                </span>
              ) : (
                <button className="mk-btn mk-btn-sm" disabled={busy} onClick={() => setOpen(r.customer_id)}>
                  加回…
                </button>
              )}
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

export function AudienceStep({
  campaign,
  editable,
  busy,
  animate,
  onAddBack,
}: {
  campaign: Campaign;
  editable: boolean;
  busy: boolean;
  /** 「AI 產生企劃」跑的時候漏斗一層一層出現 */
  animate: boolean;
  onAddBack: (customerId: string, reason: string) => void;
}) {
  const f = campaign.funnel;
  if (!f)
    return (
      <div className="mk-card">
        <h3 className="mk-card-h">③ 名單</h3>
        <p className="mk-muted">還沒有名單。按「AI 產生企劃」，程式會依規則逐層剔除。</p>
      </div>
    );
  const w = (n: number) => `${Math.max(2, (n / Math.max(1, f.matched)) * 100)}%`;
  return (
    <>
      <div className="mk-card">
        <h3 className="mk-card-h">③ 名單：漏斗</h3>
        <div className={`mk-funnel${animate ? " mk-anim" : ""}`} key={`${campaign.campaign_id}-${f.matched}-${f.final}`}>
          <div className="mk-fl mk-fl-top" style={{ animationDelay: "0s" }}>
            <span className="mk-fl-l">符合條件</span>
            <span className="mk-fl-bar"><i style={{ width: "100%" }} /></span>
            <b>{num(f.matched)}</b>
          </div>
          {f.layers.map((l, i) => (
            <div key={l.rule_id} className="mk-fl mk-fl-cut" style={{ animationDelay: `${(i + 1) * 0.7}s` }}>
              <span className="mk-fl-l">− {l.label}</span>
              <span className="mk-fl-bar"><i style={{ width: w(l.remaining) }} /><em style={{ width: w(l.removed) }} /></span>
              <b>−{num(l.removed)}</b>
              <span className="mk-rule">{l.rule_id}</span>
            </div>
          ))}
          <div className="mk-fl mk-fl-final" style={{ animationDelay: `${(f.layers.length + 1) * 0.7}s` }}>
            <span className="mk-fl-l">= 最終名單</span>
            <span className="mk-fl-bar"><i style={{ width: w(f.final) }} /></span>
            <b>{num(f.final)}</b>
          </div>
        </div>
        <p className="mk-note">拒絕行銷、不適合、KYC 過期由程式剔除，AI 和人都不能加回。</p>
        <div className="mk-pills">
          {f.by_advisor.map((a) => (
            <span key={a.advisor_id} className="mk-pill" title={a.queued ? `超過上限，${a.queued} 人排下一波（R-MK09）` : undefined}>
              {a.advisor_id} {a.advisor_name} <b>{a.count}</b>
              {a.queued ? <small>（{a.queued} 排隊）</small> : null}
            </span>
          ))}
          {f.channel_limits.map((c) => (
            <span key={c.rule_id} className="mk-pill mk-pill-warn">
              {c.label} <b>{c.count}</b> <span className="mk-rule">{c.rule_id}</span>
            </span>
          ))}
        </div>
      </div>

      <div className="mk-card">
        <h3 className="mk-card-h">
          名單 <span className="mk-muted">共 {num(f.final)} 人{campaign.audience.length < f.final ? `，顯示前 ${campaign.audience.length} 位` : ""}</span>
        </h3>
        <div className="mk-table-wrap">
          <table className="mk-table">
            <thead>
              <tr>
                <th>客戶</th>
                <th>客群</th>
                <th>理專</th>
                <th>可用通路</th>
              </tr>
            </thead>
            <tbody>
              {campaign.audience.map((r) => (
                <tr key={r.customer_id}>
                  <td>
                    {r.masked_name}
                    {r.added_back && <span className="mk-tag" title={r.added_back.reason}>手動加回</span>}
                  </td>
                  <td>{r.segment_name}</td>
                  <td>{r.advisor_name}</td>
                  <td>
                    {r.channels.map((c) => CHANNEL_LABEL[c]).join("・")}
                    {r.flags.map((fl) => (
                      <span key={fl} className="mk-rule">{fl}</span>
                    ))}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <details className="mk-details">
          <summary>排除清單（{campaign.excluded.length}）</summary>
          <ExcludedList rows={campaign.excluded} editable={editable} busy={busy} onAddBack={onAddBack} />
        </details>
        {campaign.kyc_renew.length > 0 && (
          <details className="mk-details">
            <summary>需先更新 KYC（{campaign.kyc_renew.length}）</summary>
            <ExcludedList rows={campaign.kyc_renew} editable={false} busy={busy} onAddBack={onAddBack} />
            <p className="mk-note">可以另開「KYC 即將到期」活動邀約更新。</p>
          </details>
        )}
      </div>
    </>
  );
}

