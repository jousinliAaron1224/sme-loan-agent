// 企業服務首頁（#/business）的四項服務：卡片文字、路由、點進去後代客戶送出的第一句話。
// opener 走既有的第一句話分派（partner/modules/registry.py）；企業貸款沒有 opener，點「開始辦理」直接進對話＋工作頁（POST /customer/start），開場問句與資金用途選項顯示在對話裡。
export interface BizService {
  id: string; // = 後端模組 id（registry.py）
  title: string;
  desc: string;
  opener?: string;
}

export const BIZ_SERVICES: BizService[] = [
  { id: "sme-loan", title: "企業貸款", desc: "週轉、購置設備、創業開辦；比較方案、試算月付、整理應備文件" },
  { id: "biz-account", title: "企業開戶", desc: "公司存款帳戶與企業網銀；辨識實質受益人、預約臨櫃面簽", opener: "我們公司想開立公司帳戶" },
  { id: "payroll", title: "薪資轉帳", desc: "員工名單檢核、約定書與權限、產生首次撥薪檔", opener: "我們公司想開辦薪資轉帳" },
  { id: "trade-lc", title: "進口開狀", desc: "信用狀條件一致性檢核、應提示單據、保證金試算", opener: "我們要向國外供應商進口貨物，需要開發信用狀" },
];

export const bizService = (id: string | undefined) => BIZ_SERVICES.find((x) => x.id === id);
