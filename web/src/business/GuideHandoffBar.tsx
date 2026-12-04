// F-265：企業端上方的「AI 小幫手幫您整理的需求」摘要條。讀 sessionStorage 的 guide_handoff；按 × 關掉（同時清掉）。
// 官網外框（web/src/App.tsx）在企業端上方掛這一個元件；組員的企業端程式沒有改。沒有 guide_handoff 就什麼都不畫。
import { useEffect, useState } from "react";
import { clearHandoff, HANDOFF_EVENT, readHandoff } from "../other/api";
import type { GuideHandoff } from "../other/types";
import { IconChat, IconClose } from "../site/Icons";

export function GuideHandoffBar() {
  const [h, setH] = useState<GuideHandoff | null>(() => readHandoff());
  useEffect(() => {
    const on = () => setH(readHandoff());
    window.addEventListener(HANDOFF_EVENT, on);
    return () => window.removeEventListener(HANDOFF_EVENT, on);
  }, []);
  if (!h) return null;
  return (
    <div className="guide-handoff-bar" role="status">
      <IconChat size={18} />
      <span className="guide-handoff-text">
        <b>AI 小幫手幫您整理的需求：</b>
        {h.summary}
      </span>
      <button className="guide-handoff-x" aria-label="關閉需求摘要" onClick={clearHandoff}>
        <IconClose size={18} />
      </button>
    </div>
  );
}
