// 左欄：＋新活動、活動清單、AI 建議商機卡
import type { CampaignSummary, Opportunity } from "./types";
import { num } from "./labels";

const DOT: Record<string, string> = {
  planning: "mk-dot-plan",
  compliance: "mk-dot-warn",
  approval: "mk-dot-warn",
  dispatched: "mk-dot-ok",
  closed: "mk-dot-muted",
};

export function MkLeft({
  campaigns,
  opportunities,
  selected,
  canPlan,
  busy,
  onSelect,
  onNew,
  onUseOpportunity,
}: {
  campaigns: CampaignSummary[];
  opportunities: Opportunity[];
  selected: string;
  canPlan: boolean;
  busy: boolean;
  onSelect: (id: string) => void;
  onNew: () => void;
  onUseOpportunity: (op: Opportunity) => void;
}) {
  return (
    <nav className="mk-left">
      {canPlan && (
        <button className="mk-btn mk-btn-primary mk-new" disabled={busy} onClick={onNew}>
          ＋ 新活動
        </button>
      )}
      <h3 className="mk-h">活動</h3>
      {campaigns.length === 0 && <p className="mk-muted">還沒有活動</p>}
      {campaigns.map((c) => (
        <button key={c.campaign_id} className={`mk-camp${c.campaign_id === selected ? " active" : ""}`} onClick={() => onSelect(c.campaign_id)}>
          <span className={`mk-dot ${DOT[c.status] ?? ""}`} />
          <span className="mk-camp-main">
            <b>{c.campaign_id}</b> {c.name}
            <small>
              {c.status_label}
              {c.audience_count != null ? `・${num(c.audience_count)} 人` : ""}
            </small>
          </span>
        </button>
      ))}
      <h3 className="mk-h">AI 建議商機</h3>
      {opportunities.map((op) => (
        <div key={op.opportunity_id} className="mk-opp">
          <div className="mk-opp-top">
            <span>{op.title}</span>
            <b>{num(op.count)} 人</b>
          </div>
          <div className="mk-opp-why">{op.why}</div>
          {canPlan && (
            <button className="mk-btn mk-btn-sm" disabled={busy} onClick={() => onUseOpportunity(op)}>
              用這個
            </button>
          )}
        </div>
      ))}
    </nav>
  );
}
