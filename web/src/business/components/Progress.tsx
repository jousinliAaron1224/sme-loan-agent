// 照抄自組員客戶端 repo（AI 金融夥伴）frontend/src/components/Progress.tsx，來源 commit 7b59d45；改動見 web/src/business/CustomerApp.tsx 檔頭。
// F-41 動態進度軸（共用元件）
import type { Node } from "../types";
import { displayText } from "../../lib/displayText";

const ICON = { done: "✓", running: "", blocked: "!", todo: "" } as const;

export default function Progress({ nodes, act, questions }: { nodes: Node[]; act: (b: NonNullable<Node["blocker"]>) => void; questions: () => void }) {
  return (
    <ol className="axis">
      {nodes.map((n) => {
        const left = n.questions?.filter((q) => !q.answer).length ?? 0;
        return (
          <li key={n.stage} className={n.status} aria-current={n.status === "running" || n.status === "blocked" ? "step" : undefined}>
            <i className="pt">{ICON[n.status]}</i>
            <div className="grow">
              <div className="ax-h"><b>{n.label}</b>
                {n.stage === "brief" && !!n.questions?.length && <button className="link" onClick={questions}>{left ? `查看 ${n.questions.length} 個常見問題` : "查看回覆"}</button>}
                <span>{n.status === "done" ? n.done_at : n.status === "running" ? n.eta : ""}</span></div>
              {n.status === "running" && n.agents.map((a) => (
                <div key={a.name} className="ag"><em>{a.name}</em><span className="grow">進行中：{displayText(a.activity)}</span>{n.kind === "auto" && <span className="pb"><i style={{ width: `${a.progress * 100}%` }} /></span>}</div>))}
              {n.status === "blocked" && n.blocker && <div className="stuck"><span className="lamp yellow"><i />待確認</span><span className="grow">{displayText(n.blocker.text)}</span>
                <button className="btn sm primary" onClick={() => act(n.blocker!)}>{n.blocker.label}</button></div>}
            </div>
          </li>);
      })}
    </ol>
  );
}
