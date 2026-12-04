// F-290 財管建議書引導式工作頁（變更文件 7.1）：只給 GuidedPage 設定，版型與步驟都在 ../guided/。
// 清單用既有 /api/wealth/clients，依 KYC 狀態分組（客戶旁不加「高齡」標籤，5.1）。
import { api } from "../api";
import { GuidedPage, type GuidedConfig, type ListGroup } from "../guided/GuidedPage";
import { href } from "../router";

async function loadList(): Promise<ListGroup[]> {
  const clients = await api.wealthClients();
  const ready = clients.filter((c) => c.kyc_status !== "expired");
  const kyc = clients.filter((c) => c.kyc_status === "expired");
  const item = (c: (typeof clients)[number]) => ({ id: c.customer_id, title: c.name, sub: `${c.risk_profile}型・${c.objective}` });
  return [
    { label: "待準備", items: ready.map(item) },
    { label: "需重做 KYC", items: kyc.map(item) },
  ];
}

export const config: GuidedConfig = {
  module: "wealth",
  layout: "chat",
  defaultId: "W001",
  loadList,
  onSelect: (id) => window.location.replace(href("wealth", { customer: id })),
};

export default function WealthGuided({ subjectId }: { subjectId?: string }) {
  return <GuidedPage config={config} subjectId={subjectId} />;
}
