// 線條圖示（README 14.2：2px 紅色線條、48px；不加圖示套件）
import type { ReactNode, SVGProps } from "react";

type IconProps = { size?: number } & Omit<SVGProps<SVGSVGElement>, "children">;

function Svg({ size = 48, children, ...rest }: IconProps & { children: ReactNode }) {
  return (
    <svg width={size} height={size} viewBox="0 0 48 48" fill="none" stroke="currentColor" strokeWidth={2}
      strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" {...rest}>
      {children}
    </svg>
  );
}

/** 財管建議書：文件＋上升折線 */
export function IconProposal(p: IconProps) {
  return (
    <Svg {...p}>
      <path d="M13 6h16l8 8v26a2 2 0 0 1-2 2H13a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2z" />
      <path d="M29 6v8h8" />
      <path d="M16 34l6-6 5 4 6-8" />
      <path d="M30 24h3v3" />
    </Svg>
  );
}

/** 授信報告：公司建築＋文件 */
export function IconCredit(p: IconProps) {
  return (
    <Svg {...p}>
      <path d="M8 42V14l14-7v35" />
      <path d="M22 42V18h18v24" />
      <path d="M5 42h38" />
      <path d="M13 18h4M13 25h4M13 32h4" />
      <path d="M27 25h8M27 31h8M27 37h8" />
    </Svg>
  );
}

/** 知識庫：打開的書 */
export function IconKb(p: IconProps) {
  return (
    <Svg {...p}>
      <path d="M24 12c-4-3-10-4-17-3v29c7-1 13 0 17 3 4-3 10-4 17-3V9c-7-1-13 0-17 3z" />
      <path d="M24 12v29" />
      <path d="M12 17c3 0 6 .5 8 1.5M12 23c3 0 6 .5 8 1.5M28 18.5c2-1 5-1.5 8-1.5M28 24.5c2-1 5-1.5 8-1.5" />
    </Svg>
  );
}

/** 個人帳戶：頭像 */
export function IconAccount(p: IconProps) {
  return (
    <Svg {...p}>
      <circle cx="24" cy="24" r="18" />
      <circle cx="24" cy="20" r="6" />
      <path d="M12.5 37c2.5-5 6.5-7.5 11.5-7.5s9 2.5 11.5 7.5" />
    </Svg>
  );
}

/** 帳號管理：兩個人＋齒輪 */
export function IconAdmin(p: IconProps) {
  return (
    <Svg {...p}>
      <circle cx="18" cy="17" r="6" />
      <path d="M6 38c1.5-6.5 6-10 12-10 3 0 5.5.9 7.5 2.5" />
      <circle cx="35" cy="34" r="4" />
      <path d="M35 26v3M35 39v3M27 34h3M40 34h3M29.3 28.3l2.1 2.1M38.6 37.6l2.1 2.1M29.3 39.7l2.1-2.1M38.6 30.4l2.1-2.1" />
    </Svg>
  );
}

/** 小鎖（沒權限的卡片右上角） */
export function IconLock({ size = 16, ...rest }: IconProps) {
  return (
    <svg width={size} height={size} viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth={1.6}
      strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" {...rest}>
      <rect x="3" y="7" width="10" height="7" rx="1.5" />
      <path d="M5.5 7V5a2.5 2.5 0 0 1 5 0v2" />
    </svg>
  );
}

/** 輪播左右箭頭 */
export function IconArrow({ dir, size = 22 }: { dir: "prev" | "next"; size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 22 22" aria-hidden="true">
      <path d={dir === "prev" ? "M13.5 4.5 7 11l6.5 6.5" : "M8.5 4.5 15 11l-6.5 6.5"} fill="none" stroke="currentColor"
        strokeWidth={2} strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

/** 首頁搜尋框的放大鏡（F-93） */
export function IconSearch({ size = 20 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth={2}
      strokeLinecap="round" aria-hidden="true">
      <circle cx="8.5" cy="8.5" r="5.5" />
      <path d="m13 13 4 4" />
    </svg>
  );
}

/** 法遵檢核：盾牌＋打勾 */
export function IconCompliance(p: IconProps) {
  return (
    <Svg {...p}>
      <path d="M24 6 39 12v11c0 9.5-6.4 16.4-15 19-8.6-2.6-15-9.5-15-19V12z" />
      <path d="m17 24 5 5 9-10" />
    </Svg>
  );
}

/** 行銷企劃：擴音器 */
export function IconMarketing(p: IconProps) {
  return (
    <Svg {...p}>
      <path d="M8 20h6l16-8v24l-16-8H8z" />
      <path d="M14 28l3 10h5l-2-10" />
      <path d="M36 18c2.5 1.5 4 3.8 4 6s-1.5 4.5-4 6" />
    </Svg>
  );
}

/** 投研報告：折線圖＋放大鏡 */
export function IconResearch(p: IconProps) {
  return (
    <Svg {...p}>
      <path d="M8 40V8M8 40h32" />
      <path d="m13 31 7-8 6 5 9-11" />
      <circle cx="34" cy="31" r="5" />
      <path d="m38 35 4 4" />
    </Svg>
  );
}

/** 客服品質：耳機＋打勾 */
export function IconServiceQa(p: IconProps) {
  return (
    <Svg {...p}>
      <path d="M10 28v-4a14 14 0 0 1 28 0v4" />
      <rect x="8" y="26" width="7" height="11" rx="2" />
      <rect x="33" y="26" width="7" height="11" rx="2" />
      <path d="m19 31 4 4 7-8" />
    </Svg>
  );
}
