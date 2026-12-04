// F-293 法遵檢核的引導式工作頁（變更文件 7.4，文件型）。中間是送審文件（既有 TextPages＋標色），右邊是步驟欄。
// 目前處理的發現事項在文件裡標色並捲到中間；修訂稿步驟可切 v1／v2 對照。路由接線由主代理做（App.tsx）。
import { useEffect, useState } from "react";
import { GuidedPage, type GuidedConfig, type ListGroup } from "../guided/GuidedPage";
import type { GuidedState } from "../guided/types";
import { displayBody, displayName, displayText } from "../lib/displayText";
import { href } from "../router";
import { realClient } from "./cpApi";
import { TextPages, type Focus } from "./DocView";
import { findingMarks } from "./highlight";
import type { CaseStatus, ReviewCase } from "./types";
import "./compliance.css";

const GROUPS: [string, CaseStatus[]][] = [
  ["待審", ["pending"]],
  ["審查中", ["ai_done"]],
  ["待核決", ["awaiting_sign"]],
  ["已核決", ["signed"]],
];

async function loadList(): Promise<ListGroup[]> {
  const rows = await realClient().cases();
  return GROUPS.map(([label, sts]) => ({
    label,
    items: rows.filter((c) => sts.includes(c.status)).map((c) => ({ id: c.case_id, title: displayName(c.title), sub: `${c.case_id}・${c.purpose}` })),
  })).filter((g) => g.items.length > 0);
}

/** 目前展開步驟裡的發現事項 key（finding 元件） */
function activeKey(state: GuidedState): string {
  const open = state.steps.find((s) => s.open);
  const comp = open?.components.find((c) => c.type === "finding");
  return ((comp?.data as { key?: string } | undefined)?.key) ?? "";
}

function CpDoc({ state }: { state: GuidedState }) {
  const [kase, setKase] = useState<ReviewCase | null>(null);
  const [ver, setVer] = useState(0);
  const [focus, setFocus] = useState<Focus | null>(null);
  const active = activeKey(state);
  const stamp = `${state.at}|${state.chat.length}|${state.steps.map((s) => s.status + s.summary).join(",")}|${active}`;

  useEffect(() => {
    let alive = true;
    realClient()
      .getCase(state.subject_id)
      .then((c) => {
        if (!alive) return;
        setKase(c);
        setVer(c.versions.length ? c.versions[c.versions.length - 1].no : 0);
      })
      .catch(() => alive && setKase(null));
    return () => {
      alive = false;
    };
  }, [state.subject_id, stamp]);

  useEffect(() => {
    if (active) setFocus((f) => ({ id: active, n: (f?.n ?? 0) + 1 }));
  }, [active, kase]);

  if (!kase) return <p className="cp-note">讀取文件中…</p>;
  const version = kase.versions.find((v) => v.no === ver) ?? kase.versions[kase.versions.length - 1];
  if (!version) return <p className="cp-note">尚無文件內容</p>;
  const latest = kase.versions[kase.versions.length - 1].no;
  // F-349／F-351：文件正文整行隱藏「模擬資料」「本文件為黑客松…」、行內拿掉「（虛構）」「示範」；標色是用原文片段比對（不是字元位置），
  // 片段也經同一個過濾再比對，所以標色位置不受影響。滑過標色只顯示中文說明，不顯示規則代碼。
  const marks = findingMarks(kase.findings.filter((f) => (version.no === latest ? true : f.version === version.no))).map((m) => {
    const f = kase.findings.find((x) => x.finding_id === m.id);
    return { ...m, quote: displayText(m.quote), title: displayText((f?.message ?? "").replace(/貨架/g, "商品")) };
  });
  const pages = version.pages.map((p) => displayBody(p));
  return (
    <div className="cp-doc">
      <h3>{displayName(kase.title)}</h3>
      {kase.versions.length > 1 && (
        <div className="cp-seg">
          {kase.versions.map((v) => (
            <button key={v.no} className={v.no === version.no ? "on" : ""} onClick={() => setVer(v.no)}>
              v{v.no}
              {v.source === "revise" ? " 修訂稿" : ""}
            </button>
          ))}
        </div>
      )}
      <TextPages pages={pages} marks={marks} focus={focus} active={active} onPick={() => undefined} />
    </div>
  );
}

export const config: GuidedConfig = {
  module: "compliance",
  layout: "doc",
  defaultId: "CP-001",
  loadList,
  renderDoc: (state) => <CpDoc state={state} />,
  onSelect: (id) => window.location.replace(href("compliance", { case: id })),
};

export default function ComplianceGuided({ subjectId }: { subjectId?: string }) {
  return <GuidedPage config={config} subjectId={subjectId} />;
}
