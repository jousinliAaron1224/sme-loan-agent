// 授信報告的引導式工作頁（F-291，README 23.3 第 7.2 節）：對話型版型，左欄依案件狀態分組（既有 /api/credit/cases）。
// 步驟、元件、對話都由後端 backend/app/credit/guided.py（FLOW）決定，這裡只選版型與清單。
import { api } from "../api";
import { GuidedPage, type GuidedConfig, type ListGroup } from "../guided/GuidedPage";
import { href } from "../router";

const GROUPS: [string, (status: string) => boolean][] = [
  ["待審查", (s) => s === "pending_review"],
  ["已完成", (s) => ["approved", "conditional", "returned"].includes(s)],
  ["待準備", () => true],
];

export const config: GuidedConfig = {
  module: "credit",
  layout: "chat",
  defaultId: "CR-001",
  loadList: async (): Promise<ListGroup[]> => {
    const rows = await api.creditCases();
    const groups: ListGroup[] = GROUPS.map(([label]) => ({ label, items: [] }));
    for (const c of rows) {
      const i = GROUPS.findIndex(([, ok]) => ok(c.status || ""));
      groups[i < 0 ? 0 : i].items.push({
        id: c.case_id,
        title: c.borrower_name,
        sub: `${c.case_id}・${Math.round(c.requested_amount / 10000).toLocaleString()} 萬・${c.secured ? "擔保" : "無擔保"}`,
      });
    }
    const order = ["待準備", "待審查", "已完成"];
    return groups.filter((g) => g.items.length > 0).sort((a, b) => order.indexOf(a.label) - order.indexOf(b.label));
  },
  onSelect: (id) => window.location.replace(href("credit", { case: id })),
};

export default function CreditGuided({ subjectId }: { subjectId?: string }) {
  return <GuidedPage config={config} subjectId={subjectId} />;
}
