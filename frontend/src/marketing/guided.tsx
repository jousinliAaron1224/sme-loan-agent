// F-292 行銷企劃的引導式工作頁（變更文件 7.3，對話型）。版型與互動在 guided/GuidedPage；這裡只給設定。
// 左欄：我的活動（企劃中／待核准／已派發）；商機在第 1 步的卡片裡選。路由接線由主代理做（App.tsx）。
import { GuidedPage, type GuidedConfig, type ListGroup } from "../guided/GuidedPage";
import { displayName } from "../lib/displayText";
import { href } from "../router";
import { mkApi } from "./marketingApi";
import type { CampaignStatus } from "./types";

const GROUPS: [string, CampaignStatus[]][] = [
  ["企劃中", ["planning", "compliance"]],
  ["待核准", ["approval"]],
  ["已派發", ["dispatched", "closed"]],
];

async function loadList(): Promise<ListGroup[]> {
  const rows = await mkApi().campaigns();
  return GROUPS.map(([label, sts]) => ({
    label,
    items: rows
      .filter((c) => sts.includes(c.status))
      .map((c) => ({ id: c.campaign_id, title: displayName(c.name), sub: c.audience_count != null ? `${c.audience_count} 人` : c.status_label })),
  })).filter((g) => g.items.length > 0);
}

export const config: GuidedConfig = {
  module: "marketing",
  layout: "chat",
  defaultId: "MK-001",
  loadList,
  onSelect: (id) => window.location.replace(href("marketing", { campaign: id })),
};

export default function MarketingGuided({ subjectId }: { subjectId?: string }) {
  return <GuidedPage config={config} subjectId={subjectId} />;
}
