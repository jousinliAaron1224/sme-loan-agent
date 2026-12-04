// 複製自 web/src/business/components/Progress.tsx（組員 AI 金融夥伴 commit 7b59d45），改了什麼：
// 資料改成 guided/types.ts 的 ProgressNode（label／activity／eta_seconds／done_at），拿掉 agents／blocker／常見問題；
// 跑完收成一行「✓ AI 已完成 N 項準備（HH:MM）」，點開看清單（README 23.2.3）；class 加 g- 前綴、用後台色票。
import { useState } from "react";
import { displayText } from "../lib/displayText";
import type { ProgressNode } from "./types";

export function ProgressAxis({ nodes }: { nodes: ProgressNode[] }) {
  const [open, setOpen] = useState(false);
  if (!nodes.length) return null;
  const done = nodes.every((n) => n.status === "done");
  if (done && !open)
    return (
      <button type="button" className="g-axis-sum" onClick={() => setOpen(true)}>
        ✓ AI 已完成 {nodes.length} 項準備（{nodes[nodes.length - 1].done_at}）
      </button>
    );
  return (
    <ol className="g-axis" onClick={done ? () => setOpen(false) : undefined}>
      {nodes.map((n) => (
        <li key={n.stage} className={n.status} aria-current={n.status === "running" ? "step" : undefined}>
          <i className="g-pt">{n.status === "done" ? "✓" : ""}</i>
          <div className="g-grow">
            <div className="g-ax-h">
              <b>{displayText(n.label)}</b>
              <span>{n.status === "done" ? n.done_at : n.status === "running" && n.eta_seconds ? `約 ${n.eta_seconds} 秒` : ""}</span>
            </div>
            {n.status === "running" && <div className="g-ag">{displayText(n.activity)}</div>}
          </div>
        </li>
      ))}
    </ol>
  );
}
