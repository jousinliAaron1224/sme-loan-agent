// 官網線條圖示（F-222）：自己畫的 24×24 線條 SVG，顏色跟 currentColor（不用 emoji）。
import type { ReactNode } from "react";

function Svg({ size = 24, children }: { size?: number; children: ReactNode }) {
  return (
    <svg
      viewBox="0 0 24 24"
      width={size}
      height={size}
      fill="none"
      stroke="currentColor"
      strokeWidth={1.7}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      {children}
    </svg>
  );
}

type P = { size?: number };

/** 個人 */
export const IconPerson = ({ size }: P) => (
  <Svg size={size}>
    <circle cx="12" cy="8" r="4" />
    <path d="M4 21c0-4.4 3.6-7 8-7s8 2.6 8 7" />
  </Svg>
);

/** 企業 */
export const IconBuilding = ({ size }: P) => (
  <Svg size={size}>
    <path d="M4 21V5a1 1 0 0 1 1-1h9a1 1 0 0 1 1 1v16" />
    <path d="M15 9h4a1 1 0 0 1 1 1v11" />
    <path d="M3 21h18" />
    <path d="M8 8h3M8 12h3M8 16h3M17.5 13v.01M17.5 17v.01" />
  </Svg>
);

/** AI 先整理、人再確認 */
export const IconCheckPerson = ({ size }: P) => (
  <Svg size={size}>
    <circle cx="9" cy="8" r="3.5" />
    <path d="M2.5 20c0-3.6 2.9-6 6.5-6 1.3 0 2.5.3 3.5.9" />
    <path d="M14.5 18l2 2 4.5-4.5" />
  </Svg>
);

/** 每個數字都有出處 */
export const IconSource = ({ size }: P) => (
  <Svg size={size}>
    <path d="M6 3h8l4 4v14H6z" />
    <path d="M14 3v4h4" />
    <path d="M9 12h6M9 16h4" />
  </Svg>
);

/** 不用登入就能體驗 */
export const IconUnlock = ({ size }: P) => (
  <Svg size={size}>
    <rect x="4.5" y="11" width="15" height="10" rx="2" />
    <path d="M8 11V7.5a4 4 0 0 1 7.6-1.7" />
    <path d="M12 15v2" />
  </Svg>
);

/** 理財健檢 */
export const IconPulse = ({ size }: P) => (
  <Svg size={size}>
    <path d="M3 12h4l2-5 4 10 2-5h6" />
  </Svg>
);

/** 退休試算 */
export const IconHourglass = ({ size }: P) => (
  <Svg size={size}>
    <path d="M6 3h12M6 21h12" />
    <path d="M7 3c0 5 5 6 5 9s-5 4-5 9M17 3c0 5-5 6-5 9s5 4 5 9" />
  </Svg>
);

/** 帳戶與轉帳 */
export const IconTransfer = ({ size }: P) => (
  <Svg size={size}>
    <path d="M4 8h14l-3.5-3.5" />
    <path d="M20 16H6l3.5 3.5" />
  </Svg>
);

export const IconArrow = ({ size = 18 }: P) => (
  <Svg size={size}>
    <path d="M5 12h14M13 6l6 6-6 6" />
  </Svg>
);

export const IconMenu = ({ size }: P) => (
  <Svg size={size}>
    <path d="M4 7h16M4 12h16M4 17h16" />
  </Svg>
);

export const IconClose = ({ size }: P) => (
  <Svg size={size}>
    <path d="M6 6l12 12M18 6L6 18" />
  </Svg>
);

/** 其他／AI 小幫手：對話泡泡（F-260） */
export const IconChat = ({ size }: P) => (
  <Svg size={size}>
    <path d="M5.5 4h13A1.5 1.5 0 0 1 20 5.5v9a1.5 1.5 0 0 1-1.5 1.5H10l-4.5 4v-4A1.5 1.5 0 0 1 4 14.5v-9A1.5 1.5 0 0 1 5.5 4z" />
    <path d="M8.5 10h.01M12 10h.01M15.5 10h.01" />
  </Svg>
);

/** 找真人（耳機） */
export const IconHeadset = ({ size }: P) => (
  <Svg size={size}>
    <path d="M4 14v-2a8 8 0 0 1 16 0v2" />
    <rect x="3.5" y="13" width="4" height="6" rx="1.5" />
    <rect x="16.5" y="13" width="4" height="6" rx="1.5" />
    <path d="M18.5 19c0 1.4-1.6 2-4 2h-1.5" />
  </Svg>
);

/** 重新開始 */
export const IconRefresh = ({ size }: P) => (
  <Svg size={size}>
    <path d="M20 12a8 8 0 1 1-2.3-5.7" />
    <path d="M20 4v4.5h-4.5" />
  </Svg>
);

/** 緊急（三角驚嘆號） */
export const IconAlert = ({ size }: P) => (
  <Svg size={size}>
    <path d="M12 3.5 21.5 20h-19z" />
    <path d="M12 10v4.5M12 17.5v.01" />
  </Svg>
);
