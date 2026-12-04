import { useState } from "react";
import { displayText } from "../lib/displayText";
import type { EditableRow, PendingCard } from "../types";

// 動作確認卡（F-06）：會動到錢的工具一律先停在這裡，使用者按確認才執行
// F-31：文件判讀的核對卡多一張可編輯表格；低信心或空白的格子標黃，確認時以理專改過的值為準

const COLUMN_LABELS: Record<string, string> = {
  name: "商品名稱",
  code: "代碼",
  units: "單位數",
  market_value: "市值",
  currency: "幣別",
};
const NUMERIC = new Set(["units", "market_value"]);

const show = (v: string | number | null | undefined) =>
  v === null || v === undefined ? "" : typeof v === "number" ? v.toLocaleString("zh-TW") : v;

export function ConfirmCard({
  card,
  busy,
  onDecide,
}: {
  card: PendingCard;
  busy: boolean;
  onDecide: (approve: boolean, edits?: { rows: EditableRow[] }) => void;
}) {
  const editable = card.editable;
  const [rows, setRows] = useState<EditableRow[]>(() => (editable ? editable.rows.map((r) => ({ ...r })) : []));
  const [edited, setEdited] = useState(false);

  const setCell = (i: number, col: string, value: string) => {
    setEdited(true);
    setRows((prev) => prev.map((r, j) => (j === i ? { ...r, [col]: value === "" ? null : value } : r)));
  };

  const flagged = (orig: EditableRow | undefined, col: string) =>
    !!orig && (orig[col] === null || (NUMERIC.has(col) && orig.confidence === "低"));

  return (
    <div className={`confirm-card${editable ? " confirm-wide" : ""}`} role="dialog" aria-label={card.title}>
      <div className="confirm-title">{displayText(card.title)}</div>
      <dl>
        {card.fields.map((f) => (
          <div key={f.label} className="confirm-row">
            <dt>{f.label}</dt>
            <dd>{displayText(f.value)}</dd>
          </div>
        ))}
      </dl>
      {editable && (
        <div className="confirm-table-wrap">
          <table className="confirm-table">
            <thead>
              <tr>
                {editable.columns.map((c) => (
                  <th key={c}>{COLUMN_LABELS[c] ?? c}</th>
                ))}
                <th>信心</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r, i) => (
                <tr key={i}>
                  {editable.columns.map((c) => (
                    <td key={c} className={flagged(editable.rows[i], c) ? "cell-low" : undefined}>
                      <input
                        value={show(r[c])}
                        disabled={busy}
                        inputMode={NUMERIC.has(c) ? "decimal" : undefined}
                        placeholder={flagged(editable.rows[i], c) ? "請核對" : ""}
                        aria-label={`第 ${i + 1} 筆 ${COLUMN_LABELS[c] ?? c}`}
                        onChange={(e) => setCell(i, c, e.target.value)}
                      />
                    </td>
                  ))}
                  <td className={editable.rows[i]?.confidence === "低" ? "conf-low" : "conf-high"}>
                    {String(editable.rows[i]?.confidence ?? "")}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          <div className="confirm-hint">黃色格子是模型看不清楚或沒把握的欄位，請對照原始文件核對；按確認後以表格上的值為準。</div>
        </div>
      )}
      {card.notice && <div className="confirm-notice">⚠ {displayText(card.notice)}</div>}
      <div className="confirm-actions">
        <button className="btn-cancel" disabled={busy} onClick={() => onDecide(false)}>
          取消
        </button>
        <button
          className="btn-confirm"
          disabled={busy}
          onClick={() => onDecide(true, editable && edited ? { rows } : undefined)}
        >
          {editable ? "確認寫入" : "確認執行"}
        </button>
      </div>
    </div>
  );
}
