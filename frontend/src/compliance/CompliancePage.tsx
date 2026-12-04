// 流程 C 法遵檢核頁（#/compliance?tab=review|reg&case=CP-001&reg=RF-02；README 第 15 節，F-117～F-119）。
// 介面約定：props 不改名；view＝"advisor"（法遵專員＝審查人）／"supervisor"（法遵主管＝核決人）／"admin"。
// 設計原則（15.0）：畫面先行、按鈕驅動、對話只是右下角「問 AI」、結果是卡片、字少、人做決定。
// ?demo=1：用 mock.ts 的假資料（後端還沒好時看畫面用），網址會一直帶著。
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { href, navigate } from "../router";
import type { Health } from "../types";
import "./compliance.css";
import { realClient } from "./cpApi";
import { mockClient } from "./mock";
import { RegTab } from "./RegTab";
import { ReviewTab } from "./ReviewTab";

type Tab = "review" | "reg";
const VIEW_LABEL = { advisor: "法遵專員", supervisor: "法遵主管", admin: "管理員" } as const;

export function CompliancePage({ params, view }: { params: Record<string, string>; view: "advisor" | "supervisor" | "admin" }) {
  // 頁面藏起來時 params 是 {}：不要拿空的 params 蓋掉目前狀態
  const [demo] = useState(() => params.demo === "1" || new URLSearchParams(window.location.search).get("demo") === "1");
  const viewRef = useRef(view);
  viewRef.current = view;
  const client = useMemo(() => (demo ? mockClient(() => viewRef.current) : realClient()), [demo]);
  const [tab, setTab] = useState<Tab>(params.tab === "reg" ? "reg" : "review");
  const [caseId, setCaseId] = useState(params.case ?? "");
  const [regId, setRegId] = useState(params.reg ?? "");
  const [health, setHealth] = useState<Health | null>(null);
  const [resetKey, setResetKey] = useState(0);

  useEffect(() => {
    client.health().then(setHealth);
  }, [client]);

  // 網址變了（首頁待辦、上一頁）→ 跟著切
  useEffect(() => {
    if (params.tab === "review" || params.tab === "reg") setTab(params.tab);
    if (params.case) setCaseId(params.case);
    if (params.reg) setRegId(params.reg);
  }, [params.tab, params.case, params.reg]);

  // 狀態寫回網址（replace，不多一筆上一頁）；只在這頁顯示中才寫
  useEffect(() => {
    if (!window.location.hash.startsWith("#/compliance")) return;
    const q: Record<string, string> = { tab };
    if (caseId) q.case = caseId;
    if (regId) q.reg = regId;
    if (demo) q.demo = "1";
    const next = href("compliance", q);
    if (window.location.hash !== next) window.location.replace(next);
  }, [tab, caseId, regId, demo, params]);

  const selectCase = useCallback((id: string) => setCaseId(id), []);
  const selectReg = useCallback((id: string) => setRegId(id), []);
  const openKb = useCallback((docId: string, hl: string) => navigate("kb", { doc: docId, ...(hl ? { hl } : {}), from: "compliance" }), []);

  const reset = async () => {
    await client.reset().catch(() => undefined);
    setResetKey((k) => k + 1);
  };

  const llm = health?.llm_provider ?? "mock";
  return (
    <div className="cp-page">
      <header className="topbar shell-subbar cp-subbar">
        <div className="shell-subbar-title">法遵檢核 ／</div>
        <nav className="cp-subtabs">
          <button className={tab === "review" ? "on" : ""} onClick={() => setTab("review")}>文件審查</button>
          <button className={tab === "reg" ? "on" : ""} onClick={() => setTab("reg")}>法規異動</button>
        </nav>
        <span className="cp-view">{VIEW_LABEL[view]}</span>
        {demo && <span className="badge badge-warn">示範資料（?demo=1）</span>}
        <div className="provider" title={health?.llm_error ?? ""}>
          LLM：{health ? `${health.llm_provider}${health.model ? ` (${health.model})` : ""}` : "…"}
          {health?.llm_error && <span className="badge badge-err">設定錯誤</span>}
        </div>
        <button className="btn-reset" onClick={reset}>重置 Demo</button>
      </header>
      <div className="cp-body" key={resetKey}>
        <div className="cp-tabpane" hidden={tab !== "review"}>
          <ReviewTab client={client} caseId={caseId} onSelect={selectCase} view={view} llm={llm} onOpenKb={openKb} />
        </div>
        <div className="cp-tabpane" hidden={tab !== "reg"}>
          <RegTab client={client} regId={regId} onSelect={selectReg} view={view} llm={llm} onOpenKb={openKb} />
        </div>
      </div>
    </div>
  );
}
