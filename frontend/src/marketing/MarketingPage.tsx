// 行銷企劃頁（F-142，README 變更 2026-12-04 行銷企劃 Agent 第 10 節）。介面約定：props 不改名；view＝"advisor"（行銷企劃）／"supervisor"（行銷主管）／"admin"。
// 三欄：左＝活動與 AI 建議商機；中＝五步驟橫向步驟條＋按鈕＋卡片；右＝摘要與 AI 進度。右下角「問 AI」抽屜。
// 設計原則（README 15.0）：畫面先行、按鈕驅動、對話是輔助、結果是卡片、字少、人做決定。
import { useCallback, useEffect, useRef, useState } from "react";
import type { Turn } from "../components/StepsPanel";
import type { AgentEvent } from "../types";
import { AskAi } from "./AskAi";
import { PROGRESS_STEP, STEPS } from "./labels";
import { isDemo, mkApi } from "./marketingApi";
import { mock } from "./mock";
import { CopyStep } from "./MkCopy";
import { LaunchStep } from "./MkLaunch";
import { MkLeft } from "./MkLeft";
import { AudienceStep, GoalStep, SegmentStep } from "./MkSteps";
import { MkSummary } from "./MkSummary";
import type { Campaign, CampaignGoal, CampaignSummary, Channel, MkEvent, Opportunity, ProductOption, SegmentCondition, StepKey } from "./types";
import "./marketing.css";

type View = "advisor" | "supervisor" | "admin";
const AGENT_TYPES = new Set(["turn_start", "thought", "tool_call", "tool_result", "confirmation_required", "message", "error"]);

/** 一句話告訴使用者下一步按哪裡 */
function nextHint(c: Campaign, canPlan: boolean, canApprove: boolean): string {
  if (c.status === "closed") return "活動已結案。";
  if (c.dispatch) return "名單已派發，理專聯繫中。";
  if (c.pending_actions.length) return canApprove ? "請在「⑤落地」確認。" : "已送出，等行銷主管確認。";
  if (!c.copies.length) return canPlan ? "下一步：按「AI 產生企劃」。" : "企劃中，等行銷企劃完成。";
  if (c.copies.some((x) => x.status === "block")) return "有文案沒過預檢，請到「④文案」修改。";
  const cp = c.compliance.status;
  if (cp === "none" || cp === "reject") return canPlan ? "下一步：檢查文案後按「送法遵檢核」。" : "等行銷企劃送法遵。";
  if (c.approval.status === "none" || c.approval.status === "rejected") return canPlan ? "下一步：按「送主管核准」。" : "等行銷企劃送核。";
  if (cp === "reviewing") return "法遵審查中，核決後才能派發。";
  if (c.approval.status === "approved") return canApprove ? "下一步：按「派發名單」。" : "已核准，等行銷主管派發。";
  return "";
}

export function MarketingPage({ params, view }: { params: Record<string, string>; view: View }) {
  const canPlan = view !== "supervisor";
  const canApprove = view !== "advisor";
  const demo = isDemo();
  const [campaigns, setCampaigns] = useState<CampaignSummary[]>([]);
  const [opps, setOpps] = useState<Opportunity[]>([]);
  const [products, setProducts] = useState<ProductOption[]>([]);
  const [selected, setSelected] = useState("");
  const [campaign, setCampaign] = useState<Campaign | null>(null);
  const [step, setStep] = useState<StepKey>("goal");
  const [copyTab, setCopyTab] = useState<Channel>("advisor_script");
  const [busy, setBusy] = useState("");
  const [running, setRunning] = useState<StepKey | null>(null);
  const [turns, setTurns] = useState<Turn[]>([]);
  const [msg, setMsg] = useState<{ tone: "ok" | "err"; text: string } | null>(null);
  const [listLoaded, setListLoaded] = useState(false);
  const opDone = useRef("");
  const turnSeq = useRef(1);
  const selRef = useRef(selected);
  selRef.current = selected;

  const api = mkApi();

  const loadList = useCallback(() => mkApi().campaigns().then(setCampaigns).catch((e: Error) => setMsg({ tone: "err", text: e.message })), []);
  const loadCampaign = useCallback(
    (id: string) =>
      mkApi()
        .campaign(id)
        .then((c) => {
          if (selRef.current !== id) return;
          // 後端沒回 pending_actions 時保留串流收到的確認卡（confirmation_required）
          setCampaign((prev) =>
            prev && prev.campaign_id === id && !c.pending_actions.length && !c.dispatch ? { ...c, pending_actions: prev.pending_actions } : c,
          );
        })
        .catch((e: Error) => setMsg({ tone: "err", text: e.message })),
    [],
  );

  // 初次載入：活動、商機、貨架
  useEffect(() => {
    mkApi().opportunities().then(setOpps).catch(() => setOpps([]));
    mkApi().products().then(setProducts).catch(() => setProducts([]));
    mkApi()
      .campaigns()
      .then((list) => {
        setCampaigns(list);
        setListLoaded(true);
        if (!selRef.current && !params.campaign && !params.op) {
          const first = (canApprove && list.find((c) => c.status === "approval")) || list.find((c) => c.status === "planning") || list[0];
          if (first) select(first.campaign_id);
        }
      })
      .catch((e: Error) => setMsg({ tone: "err", text: e.message }));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // 網址 ?campaign=MK-001 或 ?op=OP-01（首頁海報點進來）
  useEffect(() => {
    if (params.campaign && params.campaign !== selRef.current) select(params.campaign);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [params.campaign]);
  useEffect(() => {
    if (!params.op || !opps.length || !listLoaded || opDone.current === params.op) return;
    opDone.current = params.op;
    const op = opps.find((o) => o.opportunity_id === params.op);
    if (op) pickOpportunity(op);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [params.op, opps.length, listLoaded]);

  // 法遵審查中 → 每幾秒重抓（C 核決後狀態與修訂稿會變）
  useEffect(() => {
    if (!campaign || campaign.compliance.status !== "reviewing") return;
    const t = window.setInterval(() => {
      loadCampaign(campaign.campaign_id);
      loadList();
    }, demo ? 1500 : 5000);
    return () => window.clearInterval(t);
  }, [campaign?.campaign_id, campaign?.compliance.status, demo, loadCampaign, loadList]);

  function select(id: string) {
    setSelected(id);
    selRef.current = id;
    setCampaign(null);
    setTurns([]);
    setMsg(null);
    mkApi()
      .campaign(id)
      .then((c) => {
        if (selRef.current !== id) return;
        setCampaign(c);
        setStep(c.pending_actions.length || c.dispatch ? "launch" : c.copies.length ? "copy" : c.funnel ? "audience" : "goal");
      })
      .catch((e: Error) => setMsg({ tone: "err", text: e.message }));
  }

  /** 改了資料的請求：busy、錯誤提示、更新活動與清單 */
  const act = async (label: string, fn: () => Promise<Campaign | void>, ok?: string) => {
    setBusy(label);
    setMsg(null);
    try {
      const c = await fn();
      if (c) setCampaign(c);
      if (ok) setMsg({ tone: "ok", text: ok });
    } catch (e) {
      setMsg({ tone: "err", text: (e as Error).message });
    } finally {
      setBusy("");
      loadList();
    }
  };

  const newCampaign = () =>
    act("new", async () => {
      const c = await api.create({});
      setSelected(c.campaign_id);
      selRef.current = c.campaign_id;
      setTurns([]);
      setStep("goal");
      return c;
    });

  /** 用這個商機：同一個商機已有還沒產生的企劃中活動就直接打開（MK-001 劇本），否則開新活動 */
  function pickOpportunity(op: Opportunity) {
    const hit = campaigns.filter((c) => c.status === "planning" && c.audience_count == null).map((c) => c.campaign_id);
    act("op", async () => {
      for (const id of hit) {
        const c = await api.campaign(id);
        if (c.opportunity_id === op.opportunity_id && !c.copies.length) {
          setSelected(id);
          selRef.current = id;
          setTurns([]);
          setStep("goal");
          return c;
        }
      }
      const c = await api.create({ opportunity_id: op.opportunity_id, name: op.title, product_id: op.product_ids[0], objective: op.objective });
      setSelected(c.campaign_id);
      selRef.current = c.campaign_id;
      setTurns([]);
      setStep("goal");
      return c;
    });
  }

  /** 串流事件 → 畫面（步驟條亮燈、漏斗、預估、文案、確認卡） */
  const onEvent = (turnId: number) => (e: MkEvent) => {
    if (AGENT_TYPES.has(e.type)) setTurns((prev) => prev.map((t) => (t.id === turnId ? { ...t, events: [...t.events, e as AgentEvent] } : t)));
    setCampaign((prev) => {
      if (e.type === "campaign_updated") return e.campaign;
      if (!prev) return prev;
      switch (e.type) {
        case "campaign_progress": {
          const has = prev.progress.some((p) => p.no === e.no);
          const progress = has
            ? prev.progress.map((p) => (p.no === e.no ? { ...p, state: e.state } : p))
            : [...prev.progress, { no: e.no, label: e.label, state: e.state }];
          return { ...prev, progress };
        }
        case "segment_updated":
          return { ...prev, segment: e.segment };
        case "funnel_updated":
          return { ...prev, funnel: e.funnel, audience: e.audience ?? prev.audience, excluded: e.excluded ?? prev.excluded, kyc_renew: e.kyc_renew ?? prev.kyc_renew };
        case "estimate_updated":
          return { ...prev, estimate: e.estimate };
        case "copy_checked":
          return { ...prev, copies: [...prev.copies.filter((x) => x.channel !== e.copy.channel), e.copy] };
        case "confirmation_required":
          return { ...prev, pending_actions: [...prev.pending_actions.filter((p) => p.action_id !== e.action_id), { action_id: e.action_id, tool: e.tool, card: e.card }] };
        default:
          return prev;
      }
    });
    if (e.type === "campaign_progress") {
      const s = PROGRESS_STEP[e.no];
      if (s) {
        setRunning(s);
        setStep(s);
      }
    }
    if (e.type === "copy_checked") setCopyTab(e.copy.channel);
    if (e.type === "confirmation_required") setStep("launch");
    if (e.type === "message") setMsg({ tone: "ok", text: e.text });
    if (e.type === "error") setMsg({ tone: "err", text: e.message });
  };

  const stream = async (label: string, question: string, fn: (cb: (e: MkEvent) => void) => Promise<void>) => {
    if (!campaign) return;
    const id = campaign.campaign_id;
    const turnId = turnSeq.current++;
    setTurns((prev) => [...prev, { id: turnId, question, events: [] }]);
    setBusy(label);
    setMsg(null);
    try {
      await fn(onEvent(turnId));
    } catch (e) {
      setMsg({ tone: "err", text: (e as Error).message });
    } finally {
      setBusy("");
      setRunning(null);
      loadCampaign(id);
      loadList();
    }
  };

  const c = campaign;
  const cp = c?.compliance.status ?? "none";
  const planning = !!c && (c.status === "planning" || c.status === "compliance") && !c.dispatch;
  const editable = canPlan && planning && (cp === "none" || cp === "reject") && !busy;
  const blocked = !!c?.copies.some((x) => x.status === "block");

  const btn = {
    run: { ok: !!c && canPlan && planning && (cp === "none" || cp === "reject"), why: !canPlan ? "行銷企劃才能按" : "已送法遵，不能重新產生" },
    cp: {
      ok: !!c && canPlan && !!c.copies.length && !blocked && (cp === "none" || cp === "reject"),
      why: !canPlan ? "行銷企劃才能按" : !c?.copies.length ? "先產生文案" : blocked ? "有文案沒過預檢" : "已送法遵",
    },
    approve: {
      ok: !!c && canPlan && cp !== "none" && cp !== "reject" && (c.approval.status === "none" || c.approval.status === "rejected") && !c.pending_actions.length,
      why: !canPlan ? "行銷企劃才能按" : cp === "none" || cp === "reject" ? "先送法遵檢核" : "已送主管",
    },
    dispatch: {
      ok: !!c && canApprove && c.approval.status === "approved" && (cp === "approve" || cp === "conditional") && !c.dispatch && !c.pending_actions.length,
      why: !canApprove ? "只有行銷主管能派發" : c?.dispatch ? "已派發" : c?.approval.status !== "approved" ? "主管還沒核准" : "法遵還沒核決",
    },
  };

  const stepDone = (k: StepKey): boolean => {
    if (!c) return false;
    if (k === "goal") return !!c.goal.objective && (!!c.segment || !!c.funnel);
    if (k === "segment") return !!c.segment;
    if (k === "audience") return !!c.funnel;
    if (k === "copy") return c.copies.length > 0 && !blocked && (cp === "approve" || cp === "conditional");
    return !!c.dispatch;
  };
  const runIdx = running ? STEPS.findIndex((s) => s.key === running) : -1;

  return (
    <div className="mk">
      <MkLeft campaigns={campaigns} opportunities={opps} selected={selected} canPlan={canPlan} busy={!!busy}
        onSelect={select} onNew={newCampaign} onUseOpportunity={pickOpportunity} />

      <main className="mk-mid">
        {!c ? (
          <div className="mk-empty">{campaigns.length ? "載入中…" : canPlan ? "按左上「＋ 新活動」，或選一張 AI 建議商機。" : "還沒有活動。"}</div>
        ) : (
          <>
            <header className="mk-head">
              <h2>
                {c.campaign_id} {c.name}
              </h2>
              <span className={`mk-status-chip mk-st-${c.status}`}>{c.status_label}</span>
              {demo && (
                <span className="mk-demo" title="網址帶 ?demo=1：用前端假資料，不呼叫後端">
                  示範資料
                  <button onClick={() => { mock.reset(); window.dispatchEvent(new Event("marketing:tasks-changed")); setSelected(""); selRef.current = ""; loadList().then(() => select("MK-001")); }}>
                    重置
                  </button>
                </span>
              )}
            </header>
            <ol className="mk-stepper">
              {STEPS.map((s, i) => (
                <li key={s.key} className={`${step === s.key ? "current" : ""}${stepDone(s.key) ? " done" : ""}${runIdx >= i ? " lit" : ""}${running === s.key ? " running" : ""}`}>
                  <button onClick={() => setStep(s.key)}>
                    <span className="mk-step-no">{s.no}</span>
                    {s.label}
                  </button>
                </li>
              ))}
            </ol>
            <div className="mk-actions">
              <button className={`mk-btn ${!c.copies.length ? "mk-btn-primary" : ""}`} disabled={!!busy || !btn.run.ok} title={btn.run.ok ? undefined : btn.run.why}
                onClick={() => stream("run", "AI 產生企劃", (cb) => api.run(c.campaign_id, cb))}>
                {busy === "run" ? "AI 產生中…" : c.copies.length ? "重新產生" : "AI 產生企劃"}
              </button>
              <button className={`mk-btn ${btn.cp.ok ? "mk-btn-primary" : ""}`} disabled={!!busy || !btn.cp.ok} title={btn.cp.ok ? undefined : btn.cp.why}
                onClick={() => stream("cp", "送法遵檢核", (cb) => api.submitCompliance(c.campaign_id, cb))}>
                送法遵檢核
              </button>
              <button className={`mk-btn ${btn.approve.ok ? "mk-btn-primary" : ""}`} disabled={!!busy || !btn.approve.ok} title={btn.approve.ok ? undefined : btn.approve.why}
                onClick={() => stream("approve", "送主管核准", (cb) => api.requestApproval(c.campaign_id, cb))}>
                送主管核准
              </button>
              <button className={`mk-btn ${btn.dispatch.ok ? "mk-btn-primary" : ""}`} disabled={!!busy || !btn.dispatch.ok} title={btn.dispatch.ok ? undefined : btn.dispatch.why}
                onClick={() => stream("dispatch", "派發名單", (cb) => api.dispatch(c.campaign_id, cb))}>
                派發名單
              </button>
            </div>
            <div className={`mk-hint${msg ? ` mk-hint-${msg.tone}` : ""}`} onClick={() => setMsg(null)}>
              {msg ? msg.text : nextHint(c, canPlan, canApprove)}
            </div>

            <div className="mk-body">
              {step === "goal" && (
                <GoalStep campaign={c} products={products} opportunity={opps.find((o) => o.opportunity_id === c.opportunity_id)}
                  editable={editable} busy={!!busy} onSave={(g: Partial<CampaignGoal>) => act("goal", () => api.patchGoal(c.campaign_id, g), "目標已儲存。")} />
              )}
              {step === "segment" && (
                <SegmentStep campaign={c} editable={editable} busy={!!busy}
                  onChange={(conds: SegmentCondition[]) => act("seg", () => api.patchSegment(c.campaign_id, conds), "已重算人數、漏斗與預估。")} />
              )}
              {step === "audience" && (
                <AudienceStep campaign={c} editable={editable} busy={!!busy} animate={busy === "run"}
                  onAddBack={(id, reason) => act("addback", () => api.addBack(c.campaign_id, id, reason), "已加回名單。")} />
              )}
              {step === "copy" && (
                <CopyStep campaign={c} editable={editable} busy={!!busy} tab={copyTab} onTab={setCopyTab}
                  onSave={(ch, text) => act("copy", () => api.patchCopy(c.campaign_id, ch, text), "已重新預檢。")} />
              )}
              {step === "launch" && (
                <LaunchStep campaign={c} canApprove={canApprove} busy={!!busy}
                  onDecide={(actionId, ok) => {
                    setCampaign((p) => (p ? { ...p, pending_actions: p.pending_actions.filter((a) => a.action_id !== actionId) } : p));
                    stream("decide", ok ? "確認" : "取消", (cb) => api.decide(c.campaign_id, actionId, ok, cb));
                  }} />
              )}
            </div>
          </>
        )}
      </main>

      <MkSummary campaign={c} turns={turns} />
      {c && <AskAi key={c.campaign_id} sessionId={c.session_id} label={`${c.campaign_id} ${c.name}`} />}
    </div>
  );
}
