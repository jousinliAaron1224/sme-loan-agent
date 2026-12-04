import type { ComplianceResult, Proposal } from "../types";

// 右側「合規檢查」分頁（F-26）：最新結果（BLOCK 紅、WARN 黃、INFO 灰）＋歷次檢查（看得出退回 → 修正 → 再檢查）

export function CompliancePanel({ proposal, onOpenDoc }: { proposal: Proposal | null; onOpenDoc: (docId: string) => void }) {
  const history = proposal?.compliance_history ?? [];
  const latest: ComplianceResult | undefined = history[history.length - 1];
  if (!latest) return <div className="panel-pad muted">還沒有合規檢查結果。Agent 寫完初稿會自動檢查。</div>;
  const failed = latest.results.filter((r) => r.status === "fail");
  const passed = latest.results.filter((r) => r.status !== "fail");
  const addressed = new Set(proposal?.sections.flatMap((s) => s.addresses) ?? []);
  return (
    <div className="panel-pad compliance">
      <div className="rounds">
        {history.map((h) => (
          <span key={h.round} className={`round ${h.block_count ? "round-block" : "round-ok"}`}>
            第 {h.round} 次{h.plan_id || h.trigger ? `（${[h.plan_id, h.trigger].filter(Boolean).join("・")}）` : ""}：BLOCK {h.block_count}・WARN {h.warn_count}
          </span>
        ))}
      </div>
      <p className="muted">規則版本 {latest.rule_version ?? "—"}・純程式規則，不經 AI（鐵律 {latest.case_id ? 16 : 9}）</p>
      {failed.map((r) => (
        <div key={r.rule_id} className={`rule rule-${r.severity.toLowerCase()}`}>
          <div className="rule-head">
            <b>{r.rule_id}</b> <span className={`sev sev-${r.severity.toLowerCase()}`}>{r.severity}</span> {r.title}
            {r.severity === "WARN" && (
              <span className={`tag ${addressed.has(r.rule_id) ? "tag-ok" : "tag-todo"}`}>
                {addressed.has(r.rule_id) ? "已說明" : "待說明"}
              </span>
            )}
          </div>
          <div>{r.message}</div>
          {r.basis && r.basis.length > 0 && (
            <div className="rule-basis">
              依據：
              {r.basis.map((b) => (
                <button key={b} className="link-button inline" onClick={() => onOpenDoc(b)}>
                  {b}
                </button>
              ))}
            </div>
          )}
        </div>
      ))}
      <details>
        <summary>通過的規則（{passed.length} 條）</summary>
        {passed.map((r) => (
          <div key={r.rule_id} className="rule rule-pass">
            <b>{r.rule_id}</b> {r.title ?? r.message}
          </div>
        ))}
      </details>
    </div>
  );
}
