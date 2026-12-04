// 中欄 ④文案：最上面法遵狀態條；四個通路分頁；每篇旁邊是預檢卡片（沿用 C 的發現卡片概念，小一號）
import { useEffect, useState } from "react";
import { href } from "../router";
import type { Campaign, Channel, MkCopy } from "./types";
import { CHANNEL_LABEL, CHANNEL_ORDER, COMPLIANCE_TONE } from "./labels";

const BY_LABEL = { agent: "AI", user: "人工", compliance: "法遵修訂" } as const;
const STATUS_LABEL = { pass: "預檢通過", warn: "有提醒", block: "沒過" } as const;

export function ComplianceBar({ campaign }: { campaign: Campaign }) {
  const cp = campaign.compliance;
  return (
    <div className={`mk-cpbar mk-tone-${COMPLIANCE_TONE[cp.status]}`}>
      <span>
        法遵：<b>{cp.status_label}</b>
        {cp.status === "reviewing" && <span className="mk-spin" aria-hidden />}
      </span>
      {cp.case_id && (
        <a href={href("compliance", { case: cp.case_id })} className="mk-link">
          看案件 {cp.case_id} →
        </a>
      )}
      {cp.status === "conditional" && cp.revisions?.length ? <span>文案已換成法遵修訂稿（{cp.revisions.length} 處）</span> : null}
    </div>
  );
}

export function CopyStep({
  campaign,
  editable,
  busy,
  tab,
  onTab,
  onSave,
}: {
  campaign: Campaign;
  editable: boolean;
  busy: boolean;
  tab: Channel;
  onTab: (c: Channel) => void;
  onSave: (channel: Channel, text: string) => void;
}) {
  const copy: MkCopy | undefined = campaign.copies.find((c) => c.channel === tab);
  const [text, setText] = useState(copy?.text ?? "");
  useEffect(() => {
    setText(copy?.text ?? "");
  }, [copy?.text, copy?.version, tab, campaign.campaign_id]);
  const dirty = text !== (copy?.text ?? "");
  const len = text.length;

  return (
    <div className="mk-card">
      <h3 className="mk-card-h">④ 文案</h3>
      <ComplianceBar campaign={campaign} />
      <div className="mk-tabs" role="tablist">
        {CHANNEL_ORDER.map((ch) => {
          const c = campaign.copies.find((x) => x.channel === ch);
          return (
            <button key={ch} role="tab" aria-selected={tab === ch} className={tab === ch ? "active" : ""} onClick={() => onTab(ch)}>
              {CHANNEL_LABEL[ch]}
              {c && <span className={`mk-dot mk-dot-${c.status === "block" ? "block" : c.status === "warn" ? "warn" : "ok"}`} />}
            </button>
          );
        })}
      </div>
      {!copy && !editable ? (
        <p className="mk-muted">還沒有文案。</p>
      ) : (
        <div className="mk-copy">
          <div className="mk-copy-text">
            <textarea value={text} readOnly={!editable} onChange={(e) => setText(e.target.value)} rows={tab === "sms" ? 3 : 7}
              placeholder={copy ? "" : "按「AI 產生企劃」讓 AI 寫，或自己寫"} />
            <div className="mk-copy-foot">
              <span className={tab === "sms" && len > 70 ? "mk-over" : "mk-muted"}>
                {len}{tab === "sms" ? " / 70" : ""} 字
                {copy ? `・第 ${copy.version} 版（${BY_LABEL[copy.history[copy.history.length - 1]?.by ?? "agent"]}）` : ""}
              </span>
              {editable && (
                <button className="mk-btn mk-btn-sm" disabled={busy || !dirty || !text.trim()} onClick={() => onSave(tab, text)}>
                  重新預檢
                </button>
              )}
            </div>
            {copy && copy.history.length > 1 && (
              <details className="mk-details">
                <summary>歷程（{copy.history.length} 版）</summary>
                {copy.history.map((h) => (
                  <div key={h.version} className="mk-hist">
                    <span className={`mk-badge mk-badge-${h.status}`}>第 {h.version} 版・{BY_LABEL[h.by]}・{STATUS_LABEL[h.status]}</span>
                    <p>{h.text}</p>
                    {h.checks.filter((k) => k.severity === "BLOCK").map((k) => (
                      <small key={k.rule_id} className="mk-hist-rule">{k.rule_id} {k.message}</small>
                    ))}
                  </div>
                ))}
              </details>
            )}
          </div>
          <div className="mk-checks">
            <div className="mk-checks-h">預檢</div>
            {!copy && <p className="mk-muted">存檔後自動預檢</p>}
            {copy && copy.checks.length === 0 && <div className="mk-find mk-find-ok">✓ 通過</div>}
            {copy?.checks.map((k, i) => (
              <div key={`${k.rule_id}-${i}`} className={`mk-find mk-find-${k.severity.toLowerCase()}`}>
                <div className="mk-find-top">
                  <span className="mk-sev">{k.severity}</span>
                  <span className="mk-rule">{k.rule_id}</span>
                </div>
                <div>{k.message}</div>
                {k.quote && <q>{k.quote}</q>}
                {k.suggestion && (
                  <details>
                    <summary>建議改法</summary>
                    {k.suggestion}
                  </details>
                )}
              </div>
            ))}
            {copy?.revised_by_compliance && campaign.compliance.revisions?.filter((r) => r.channel === tab).map((r, i) => (
              <div key={i} className="mk-find mk-find-info">
                <div className="mk-find-top">
                  <span className="mk-sev">法遵修訂</span>
                </div>
                <del>{r.before}</del>
                <ins>{r.after}</ins>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
