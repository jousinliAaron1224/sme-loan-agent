// AI 小幫手（F-260～F-275）前端型別：照變更文件 README變更_20261204_其他與AI小幫手.md 第 7、8 節。
// 後端版是 backend/app/guide/types.py（子代理 G1 寫）；欄位名以兩邊合併時對齊的結果為準，改名要兩邊一起改。

/** 7.1 功能目錄 data/public/feature_catalog.json 的一筆（F-262） */
export interface FeatureEntry {
  id: string; // 例：business.loan_apply
  name: string;
  segment: "personal" | "business";
  summary: string; // 一句話，≤ 30 字
  when_to_use?: string; // 給 Agent 判斷用，畫面不顯示
  keywords?: string[];
  route: string; // 官網路由，例：#/business
  status: "available" | "coming_soon";
}

/** GET /api/public/guide/catalog 回傳（後端可回陣列，或包一層 {features: [...]}，前端兩種都收） */
export type CatalogResponse = FeatureEntry[] | { features: FeatureEntry[] };

/** recommend_feature 推薦的一張卡（F-264）：至少有 id、reason；其他欄位缺的話前端用目錄補 */
export interface FeatureCard extends Partial<FeatureEntry> {
  id: string;
  reason: string; // 為什麼適合您，≤ 40 字
}

/** 緊急處理卡的一段（F-267；emergency_rules.json 每條規則對應一段） */
export interface EmergencySection {
  rule_id: string; // EM-01～EM-04
  title?: string;
  lines: string[];
}

/** POST /api/public/guide/chat 的 body */
export interface ChatRequest {
  conversation_id: string; // 前端產生的 UUID
  message: string; // ≤ 500 字（F-271）
  page?: "home" | "personal" | "business" | "other"; // F-275：從哪一頁打開
}

/** POST /api/public/guide/chat 回的 NDJSON 串流事件（8.4） */
export type GuideEvent =
  | { type: "text_delta"; text: string }
  | { type: "choices"; options: string[]; question?: string } // ask_choice：問題本身用 text_delta 送，這裡只放 2～4 個選項
  | { type: "feature_cards"; cards: FeatureCard[]; summary: string } // summary = 帶著走的需求摘要（≤ 80 字，F-265）
  | { type: "emergency_card"; title?: string; sections: EmergencySection[] }
  | { type: "handoff_form"; summary: string } // offer_handoff：打開留言單並預填摘要
  | { type: "done"; turn?: number; remaining_turns?: number }
  | { type: "error"; message: string };

/** POST /api/public/guide/reset 的 body */
export interface ResetRequest {
  conversation_id: string;
}

/** 方便聯絡的時段（6.4） */
export const TIME_SLOTS = ["平日白天", "平日晚上", "週末"] as const;
export type TimeSlot = (typeof TIME_SLOTS)[number];

/** POST /api/public/guide/handoffs 的 body（F-268）：不收身分證字號、帳號、密碼 */
export interface HandoffRequest {
  conversation_id: string;
  name: string; // 1～20 字
  contact_method: "phone" | "email";
  contact: string; // 電話 8～15 位數字（可含 -）或 Email
  time_slots: TimeSlot[];
  summary: string; // 1～300 字，後端會再遮罩（F-269）
  confirmed: true; // 沒帶 → 400
}

/** 留言建立成功 */
export interface HandoffResponse {
  id: string; // GL-YYYYMMDD-NNN
  message?: string;
}

/** sessionStorage 的 guide_handoff（F-265）：按「前往 →」時寫入，目標頁面讀出來顯示摘要條 */
export interface GuideHandoff {
  summary: string; // ≤ 80 字
  feature_id: string;
  feature_name: string;
  route: string;
  created_at: string; // ISO 時間
}

export const GUIDE_HANDOFF_KEY = "guide_handoff";
