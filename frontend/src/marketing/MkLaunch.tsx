// 中欄 ⑤落地：等確認的卡片（只有行銷主管能確認）、派發後各理專進度、企劃書預覽（變更文件第 11 節）
import { ConfirmCard } from "../components/ConfirmCard";
import type { Campaign, PendingAction } from "./types";
import { CHANNEL_LABEL, CHANNEL_ORDER, num, pct, wan } from "./labels";

function WaitingCard({ action }: { action: PendingAction }) {
  return (
    <div className="mk-wait">
      <div className="mk-wait-h">{action.card.title}：等行銷主管確認</div>
      <dl>
        {action.card.fields.map((f) => (
          <div key={f.label}>
            <dt>{f.label}</dt>
            <dd>{f.value}</dd>
          </div>
        ))}
      </dl>
    </div>
  );
}

function PlanTable({ head, rows }: { head: string[]; rows: (string | number)[][] }) {
  return (
    <table className="mk-table mk-table-plan">
      <thead>
        <tr>{head.map((h) => <th key={h}>{h}</th>)}</tr>
      </thead>
      <tbody>
        {rows.map((r, i) => (
          <tr key={i}>{r.map((v, j) => <td key={j}>{typeof v === "number" ? num(v) : v}</td>)}</tr>
        ))}
      </tbody>
    </table>
  );
}

export function LaunchStep({
  campaign,
  canApprove,
  busy,
  onDecide,
}: {
  campaign: Campaign;
  canApprove: boolean;
  busy: boolean;
  onDecide: (actionId: string, approve: boolean) => void;
}) {
  const c = campaign;
  const f = c.funnel;
  const e = c.estimate;
  const d = c.dispatch;
  return (
    <>
      {c.pending_actions.map((a) =>
        canApprove ? (
          <div key={a.action_id} className="mk-confirm-wrap">
            <ConfirmCard card={{ action_id: a.action_id, ...a.card }} busy={busy} onDecide={(ok) => onDecide(a.action_id, ok)} />
          </div>
        ) : (
          <WaitingCard key={a.action_id} action={a} />
        ),
      )}

      {d && (
        <div className="mk-card">
          <h3 className="mk-card-h">
            已派發 <span className="mk-muted">{d.dispatched_at}・{d.by}・{num(d.total)} 人{d.queued ? `（另 ${num(d.queued)} 人排下一波）` : ""}</span>
          </h3>
          <p className="mk-note">系統沒有發送任何簡訊、LINE、Email；理專自行聯繫。</p>
          <div className="mk-prog">
            {d.per_advisor.map((p) => (
              <div key={p.advisor_id} className="mk-prog-row">
                <span className="mk-prog-l">{p.advisor_id} {p.advisor_name}</span>
                <span className="mk-prog-bar" title={`已聯繫 ${p.contacted}／有興趣 ${p.interested}／不需要 ${p.declined}`}>
                  <i className="mk-seg-int" style={{ width: `${(p.interested / Math.max(1, p.leads)) * 100}%` }} />
                  <i className="mk-seg-con" style={{ width: `${((p.contacted - p.interested - p.declined) / Math.max(1, p.leads)) * 100}%` }} />
                  <i className="mk-seg-dec" style={{ width: `${(p.declined / Math.max(1, p.leads)) * 100}%` }} />
                </span>
                <span className="mk-prog-v">{p.contacted}/{p.leads}</span>
              </div>
            ))}
            {d.overall && (
              <div className="mk-prog-row mk-prog-all">
                <span className="mk-prog-l">全部</span>
                <span className="mk-muted">已聯繫 {num(d.overall.contacted)}・有興趣 {num(d.overall.interested)}・不需要 {num(d.overall.declined)}・待聯繫 {num(d.overall.todo)}</span>
              </div>
            )}
            <div className="mk-legend">
              <span><i className="mk-seg-int" />有興趣</span>
              <span><i className="mk-seg-con" />已聯繫</span>
              <span><i className="mk-seg-dec" />不需要</span>
            </div>
          </div>
        </div>
      )}

      <div className="mk-card mk-plan">
        <h3 className="mk-card-h">企劃書預覽</h3>
        <div className="mk-cover">
          <div className="mk-cover-t">{c.campaign_id} {c.name}</div>
          <div className="mk-cover-m">
            企劃人 {c.owner_name}・期間 {c.goal.start}～{c.goal.end}・狀態 {c.status_label}
          </div>
          <div className="mk-ai-note">本企劃書由 AI 輔助產生，數字由程式計算，經行銷企劃人員審閱；核准與派發由主管決定。</div>
        </div>
        {c.plan.length === 0 && <p className="mk-muted">按「AI 產生企劃」後，這裡會出現企劃書。</p>}
        {c.plan.map((s) => (
          <section key={s.section_id} className="mk-psec">
            <h4>
              {s.title}
              <span className={`mk-by mk-by-${s.by}`}>{s.by === "program" ? "程式" : s.by === "agent" ? "AI" : "程式＋AI"}</span>
            </h4>
            <p>{s.text}</p>
            {s.section_id === "screening" && f && (
              <PlanTable head={["層", "規則", "剔除", "剩下"]}
                rows={[["符合條件", "", "", f.matched], ...f.layers.map((l) => [l.label, l.rule_id, l.removed, l.remaining]), ["最終名單", "", "", f.final]]} />
            )}
            {s.section_id === "product" && (
              <PlanTable head={["商品", "RR", "目的"]} rows={[[c.goal.product_name, c.goal.product_rr ? `RR${c.goal.product_rr}` : "—", c.goal.objective_label]]} />
            )}
            {s.section_id === "channels" && c.copies.length > 0 && (
              <PlanTable head={["通路", "預檢", "法遵"]}
                rows={CHANNEL_ORDER.filter((ch) => c.copies.some((x) => x.channel === ch)).map((ch) => {
                  const x = c.copies.find((y) => y.channel === ch)!;
                  return [CHANNEL_LABEL[ch], x.status === "block" ? "沒過" : "通過", `${c.compliance.status_label}${c.compliance.case_id ? ` ${c.compliance.case_id}` : ""}`];
                })} />
            )}
            {s.section_id === "estimate" && e && (
              <>
                <PlanTable head={["項目", "預估", "怎麼算的"]}
                  rows={e.lines.map((l) => [l.label, l.unit === "元" ? wan(l.value) : l.unit === "%" ? pct(l.value) : `${num(l.value)} ${l.unit}`, l.how])} />
                {e.low_sample && <p className="mk-warn-line">樣本少，參考用</p>}
              </>
            )}
          </section>
        ))}
      </div>
    </>
  );
}
