// 後端回應（Api*，正本 backend/app/research/types.py）→ 畫面用的形狀（ResearchReport…）。
// 後端沒有的欄位（快照表、新聞與總經清單、段落問題、發布關卡）由 facts、last_check 推出來。
import type {
  ApiCheck, ApiChart, ApiData, ApiReport, ApiReportSummary, ApiSection, ChartSpec, ClientVersion, HouseViewRow, Move, PublishGates,
  ReportSummary, ResearchReport, RsCheck, RsMacro, RsNews, RsReviewQuestion, RsSection, RsSentence, SectionProblem, SnapshotRow,
} from "./types";

const BRACKET = /\[([^[\]]+)\]/g;
const ID = /^(D|MV|CH|ST|N|MC|RS)-[\w.-]+$/;

/** 事實區文字 → 一句一列，句中 [ID] 抽成 sources */
export function splitFacts(text: string): RsSentence[] {
  return text
    .split(/(?<=[。！？])|\n+/)
    .map((t) => t.trim())
    .filter(Boolean)
    .map((t) => {
      const sources: string[] = [];
      const clean = t.replace(BRACKET, (m, inner: string) => {
        const ids = inner.split(/[、,，\s]+/).filter((x) => ID.test(x));
        if (!ids.length) return m;
        sources.push(...ids);
        return "";
      });
      return { text: clean.replace(/\s+([。，！？])/g, "$1").trim(), sources };
    })
    .filter((s) => s.text || s.sources.length);
}

export const joinFacts = (facts: RsSentence[]) => facts.map((f) => `${f.text}${f.sources.map((s) => `[${s}]`).join("")}`).join("\n");

/** 在 evidence（任意巢狀）裡找 key 的值；section_id 也認 s0～s8 當 key 的寫法 */
function collect(x: unknown, key: string, out: string[] = []): string[] {
  if (Array.isArray(x)) x.forEach((v) => collect(v, key, out));
  else if (x && typeof x === "object")
    for (const [k, v] of Object.entries(x as Record<string, unknown>)) {
      if (k === key && typeof v === "string") out.push(v);
      else if (key === "section_id" && /^s\d+$/.test(k)) out.push(k);
      collect(v, key, out);
    }
  return out;
}

export function adaptCheck(c: ApiCheck | null | undefined, round: number): RsCheck | null {
  if (!c) return null;
  return {
    round, checked_at: c.checked_at, edition: c.edition, block_count: c.block_count, warn_count: c.warn_count,
    results: c.results.map((r) => ({
      rule_id: r.rule_id, title: r.title, severity: r.severity, status: r.status, message: r.message,
      section_id: collect(r.evidence, "section_id")[0]?.split(".")[0] ?? null,
      quote: collect(r.evidence, "quote")[0] ?? null,
      basis: Array.isArray(r.basis) ? r.basis.join("；") : String(r.basis ?? ""),
    })),
  };
}

export function adaptSection(s: ApiSection, check: RsCheck | null): RsSection {
  const problems: SectionProblem[] = (check?.results ?? [])
    .filter((r) => r.status === "fail" && r.section_id === s.section_id)
    .map((r) => ({ rule_id: r.rule_id, severity: r.severity, message: r.message, quote: r.quote ?? undefined }));
  return {
    section_id: s.section_id, no: s.no, key: s.key, title: s.title, cite_id: s.kb_id, advisor_only: s.advisor_only,
    facts: s.has_fact ? splitFacts(s.fact_text) : [], view: s.has_view ? s.view_text : "",
    chart_ids: s.chart_ids, table: null, updated_by: s.by === "human" ? "researcher" : "agent", problems,
  };
}

function adaptChart(c: ApiChart): ChartSpec {
  const pct = c.unit === "pct";
  return {
    chart_id: c.chart_id, type: c.chart_type === "line" ? "line" : "bar", title: c.title,
    unit: pct ? "%" : c.unit === "sigma" ? "σ" : c.unit, x_labels: c.categories,
    series: c.series.map((s) => ({ name: s.name, values: s.values.map((v) => (v === null ? 0 : pct ? +(v * 100).toFixed(2) : v)) })),
    source: c.source, as_of: c.as_of, fact_ids: c.fact_ids,
  };
}

const num = (v: unknown) => (typeof v === "number" ? v : 0);
const rec = (v: unknown): Record<string, unknown> => (v && typeof v === "object" ? (v as Record<string, unknown>) : {});
const CONCLUSION: Record<string, string> = { approve: "同意", conditional: "修改後同意", reject: "不同意" };

export function adaptReport(a: ApiReport, data?: ApiData | null): ResearchReport {
  const check = adaptCheck(a.last_check, a.check_rounds);
  const facts: ResearchReport["facts"] = Object.fromEntries(
    Object.values(a.facts).map((f) => {
      const v = f.value;
      const display = typeof v === "number"
        ? f.unit === "pct" ? `${v > 0 ? "+" : ""}${(v * 100).toFixed(2)}%` : f.unit === "sigma" ? `${v > 0 ? "+" : ""}${v.toFixed(2)}σ` : String(v)
        : f.kind === "stress" && typeof rec(v).loss_pct === "number" ? `${(num(rec(v).loss_pct) * 100).toFixed(1)}%`
          : typeof v === "string" ? v : "";
      return [f.fact_id, { fact_id: f.fact_id, label: f.label, value: typeof v === "number" || typeof v === "string" ? v : display, display, method: f.method, source: f.source, as_of: f.as_of }];
    }),
  );
  // 市場快照：market 事實依 series_id 分組；名稱取同序列各 label 的共同前綴
  const bySeries = new Map<string, Record<string, number>>();
  const names = new Map<string, string>();
  for (const f of Object.values(a.facts)) {
    if (f.kind !== "market" || !f.series_id) continue;
    const m = f.fact_id.slice(f.fact_id.lastIndexOf("-") + 1);
    const row = bySeries.get(f.series_id) ?? {};
    row[m] = num(f.value);
    bySeries.set(f.series_id, row);
    const prev = names.get(f.series_id);
    let i = 0;
    if (prev) while (i < prev.length && prev[i] === f.label[i]) i++;
    names.set(f.series_id, prev ? prev.slice(0, i).trim() : f.label);
  }
  const snapshot: SnapshotRow[] = [...bySeries.entries()].map(([id, r]) => ({
    index_id: id, name: names.get(id) ?? id, ret_1m: r["1M"] ?? 0, ret_3m: r["3M"] ?? 0, ret_ytd: r.YTD ?? 0, ret_1y: r["1Y"] ?? 0,
    vol_1y: r.VOL ?? 0, max_drawdown: r.MDD ?? 0, rank_1m: r.RANK ?? 0,
  })).sort((x, y) => (x.rank_1m || 99) - (y.rank_1m || 99));
  const allText = [...a.sections, ...a.client_sections].map((s) => `${s.fact_text}${s.view_text}`).join(" ")
    + (a.house_view?.items.flatMap((i) => i.evidence).join(" ") ?? "");
  const news: RsNews[] = Object.values(a.facts).filter((f) => f.kind === "news").map((f) => {
    const v = rec(f.value);
    return {
      news_id: f.fact_id, date: String(v.date ?? f.as_of), title: String(v.title ?? f.label), body: String(v.body ?? (typeof f.value === "string" ? f.value : "")),
      topics: (v.topics as string[]) ?? [], assets: (v.asset_classes as string[]) ?? [], source_label: String(v.source ?? f.source), cited: allText.includes(f.fact_id),
    };
  });
  const macro: RsMacro[] = Object.values(a.facts).filter((f) => f.kind === "macro").map((f) => {
    const v = rec(f.value);
    return {
      indicator_id: f.fact_id, name: String(v.name ?? f.label), latest: num(v.latest ?? v.value ?? f.value), previous: num(v.previous ?? v.prev),
      unit: String(v.unit ?? ""), released_on: String(v.released_on ?? f.as_of), cited: allText.includes(f.fact_id),
    };
  });
  if (data?.snapshot?.rows?.length)
    snapshot.splice(0, snapshot.length, ...data.snapshot.rows.map((r) => ({
      index_id: r.series_id, name: r.name, ret_1m: r.return_1m, ret_3m: r.return_3m, ret_ytd: r.return_ytd, ret_1y: r.return_1y,
      vol_1y: r.vol_1y, max_drawdown: r.mdd_1y, rank_1m: r.rank_1m,
    })).sort((x, y) => x.rank_1m - y.rank_1m));
  if (data?.news?.length)
    news.splice(0, news.length, ...data.news.map((n) => ({
      news_id: n.news_id, date: n.date, title: n.title, body: n.body, topics: n.topics, assets: n.asset_classes, source_label: n.source,
      cited: n.cited || allText.includes(n.news_id),
    })));
  if (data?.macro?.length)
    macro.splice(0, macro.length, ...data.macro.map((m) => ({
      indicator_id: m.indicator_id, name: m.name, latest: m.latest, previous: m.previous, unit: m.unit, released_on: m.released_on, cited: allText.includes(m.indicator_id),
    })));
  const prevReason = new Map((data?.house_view_prev?.items ?? []).map((i) => [i.asset_class, i.reason]));
  const moves: Move[] = (a.moves.length ? a.moves : data?.moves ?? []).map((m) => ({
    move_id: m.move_id, kind: m.kind, index_id: m.series_ids[0] ?? null, name: m.label, ret_1m: m.return_1m, z: m.z,
    message: m.kind === "combo" ? `組合訊號 ${m.signal_id ?? ""}` : `超過 ${m.threshold ?? 2}σ 門檻`, fact_ids: m.fact_ids,
  }));
  const house_view: HouseViewRow[] = (a.house_view?.items ?? []).map((i) => {
    const ok = !i.changed || (i.evidence.length >= 2 && !!i.reason.trim());
    return {
      asset: i.asset_class, name: i.label, prev: i.prev_view, prev_reason: prevReason.get(i.asset_class) ?? "", stance: i.view, reason: i.reason, evidence: i.evidence,
      changed: i.changed, ok, problem: ok ? "" : `觀點變更要有理由與至少 2 個證據（目前 ${i.evidence.length} 個）`,
      edited_by: a.house_view?.updated_by === "human" ? "researcher" : "agent",
    };
  });
  const review_questions: RsReviewQuestion[] = a.review_questions.map((q) => ({
    question_id: q.q_id, severity: q.severity, section_id: q.section_id, question: q.question, evidence: q.evidence,
    answer: q.reply || null, answered_by: q.reply ? "研究員" : null, answered_at: null,
    resolution: q.status === "open" ? "open" : q.reply ? "answered" : "edited",
  }));
  const c = a.compliance;
  const client_version: ClientVersion | null = a.client_sections.length || c.case_id ? {
    sections: a.client_sections.map((s) => adaptSection(s, null)), disclaimers: [], generated_at: "",
    compliance_case_id: c.case_id || null,
    compliance_status: c.status === "signed" ? "signed" : c.status === "submitted" ? "reviewing" : "none",
    conclusion: c.conclusion || null, conclusion_label: CONCLUSION[c.conclusion] ?? "", revised: c.revised, check: adaptCheck(a.client_check, 1),
  } : null;
  const cok = c.status === "signed" && c.conclusion !== "reject";
  const reasons: string[] = a.publish_problems ? [...a.publish_problems] : [];
  if (!a.publish_problems) {
    if (!a.sections.length) reasons.push("還沒起草");
    if (a.block_count) reasons.push(`規則檢查還有 ${a.block_count} 個 BLOCK`);
    if (a.sections.length && !a.review_questions.length) reasons.push("還沒 AI 審稿");
    if (a.open_high) reasons.push(`審稿 high 問題還有 ${a.open_high} 題沒處理`);
    if (!cok) reasons.push("客戶版還沒經法遵核決");
  }
  const gates: PublishGates = {
    block_count: a.block_count, high_open: a.open_high, compliance_ok: cok,
    can_publish: !reasons.length && a.sections.length > 0 && a.status !== "published" && !a.locked, reasons,
  };
  return {
    report_id: a.report_id, title: a.title, kind: "monthly", as_of: a.as_of, author: a.author, status: a.status, status_label: a.status_label,
    locked: a.locked, ai_disclaimer: "本報告由 AI 輔助撰寫，事實與數字由程式計算並附出處；觀點由研究員負責，經研究主管核定後發布。",
    session_id: a.session_id, sections: a.sections.map((s) => adaptSection(s, check)), client_version, facts, news, macro, snapshot, moves,
    charts: a.charts.map(adaptChart), house_view, check, check_history: check ? [check] : [], review_questions,
    publish: {
      requested_by: null, requested_at: null, pending_action: a.publish_request ? { action_id: a.publish_request.action_id, ...a.publish_request.card } : null, published_by: a.published_by || null,
      published_at: a.published_at || null, kb_doc_id: a.status === "published" ? a.report_id : null,
    },
    gates,
  };
}

export function adaptSummary(s: ApiReportSummary): ReportSummary {
  return { report_id: s.report_id, title: s.title, as_of: s.as_of, status: s.status, status_label: s.status_label, block_count: null, high_open: null, compliance_status: "none" };
}
