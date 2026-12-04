// F-361 官網共用顯示過濾（README 21.0／第七份）：規則照抄後台 frontend/src/lib/displayText.ts（鐵律 31：官網不 import frontend/）。
// 後端同一份規則在 backend/app/display_text.py；三邊改一邊要改另兩邊（T-HN-262 掃描測試比對規則表一致）。
// 用法：
//   displayName(名稱)  客戶、企業、行員、案件、商品、文件標題：「王建民（虛構）」→「王建民」、「示範銀行」→「本行」、「示範全球…基金」→「全球…基金」
//   displayText(句子)  一般句子、按鈕、清單文字：同上，另外拿掉「・示範模式模擬」「（模擬資料）」這類括號說明
//   displayBody(正文)  文件正文（多行）：整行隱藏「模擬資料」「示範資料」「本文件為黑客松示範用…」，其他行照 displayText
// 送回後端的值（選項、欄位值）一律用原文，只有顯示用過濾後的字。FAKE- 開頭的遮罩證號不受影響。
// 這支檔不 import 任何東西。

/** 依序套用；前面的比較具體，最後才是通用的「示範」「虛構」刪除 */
const INLINE: [RegExp, string][] = [
  [/本文件為黑客松[^。\n]*。?/g, ""],
  [/(?:示範銀行|本行)模擬資料/g, "本行資料"],
  [/模擬聯徵/g, "聯徵"],
  [/模擬資料與假設情境/g, "假設情境"],
  [/模擬歷史資料/g, "歷史資料"],
  [/為模擬資料、非保證/g, "為試算結果、非保證"],
  [/[・\s]*示範模式模擬/g, ""],
  [/[・\s]*示範模式/g, ""],
  [/[（(]\s*模擬資料\s*[（(]?\s*虛構\s*[)）]?\s*[)）]/g, ""],
  [/模擬資料\s*[（(]\s*虛構\s*[)）]/g, ""],
  [/[（(]\s*(?:虛構|模擬|示範|模擬資料|示範資料|虛構資料)\s*[)）]/g, ""],
  [/虛構示範值/g, "參考值"],
  [/示範用/g, "內部參考用"],
  [/示範門檻/g, "內部門檻"],
  [/示範銀行/g, "本行"],
  [/示範/g, ""],
  [/\bR-(?:W|C|CP|RS|QA)\d{2}[：:]\s*/g, ""],
  [/虛構的/g, ""],
  [/虛構/g, ""],
];

/** 整行隱藏的行（比對前先去掉開頭的 markdown 記號與空白） */
const HIDE_LINE: RegExp[] = [
  /^(?:模擬資料|示範資料|虛構資料)\s*(?:[（(]\s*虛構\s*[)）])?\s*[。.]?$/,
  /^本文件為黑客松/,
];

const LEAD = /^[\s>*_#\-|]+/;

export function displayText(s: string | null | undefined): string {
  if (s == null) return "";
  let out = String(s);
  for (const [re, to] of INLINE) out = out.replace(re, to);
  return out;
}

export function displayName(s: string | null | undefined): string {
  return displayText(s).trim();
}

export function hiddenLine(line: string): boolean {
  const core = line.replace(LEAD, "").replace(/[*_]+$/g, "").trim();
  return !!core && HIDE_LINE.some((re) => re.test(core));
}

export function displayBody(s: string | null | undefined): string {
  if (s == null) return "";
  return String(s)
    .split("\n")
    .filter((l) => !hiddenLine(l))
    .map(displayText)
    .join("\n");
}
