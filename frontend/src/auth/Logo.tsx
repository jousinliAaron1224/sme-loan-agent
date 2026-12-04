// logo（F-80，README 附錄 A）：紅色圓角方塊＋白色文件＋打勾＋右上四角星（AI）。
// variant="inverse"：登入頁紅底用的反白版（方塊白、文件 #C8161D、線與勾白）。
// 註：變更文件第 6 節把 Logo 放在 shell/，但 shell/ 是外框子代理的資料夾，改放這裡，外框從這裡 import。
import "./auth.css";

const BRAND = "#C8161D";

export function Logo({ size = 36, variant = "default" }: { size?: number; variant?: "default" | "inverse" }) {
  const inv = variant === "inverse";
  const square = inv ? "#fff" : BRAND;
  const doc = inv ? BRAND : "#fff";
  const fold = inv ? "#9F1218" : "#F3B5B7";
  const mark = inv ? "#fff" : BRAND;
  // 附錄 A 寫反白版的星星也是白色，但星星在白色方塊裡面會看不見，所以反白版的星星用品牌紅
  const star = inv ? BRAND : "#fff";
  return (
    <svg
      xmlns="http://www.w3.org/2000/svg"
      viewBox="0 0 64 64"
      width={size}
      height={size}
      role="img"
      aria-label="金融 AI 工作台"
      className="auth-logo"
    >
      <rect width="64" height="64" rx="14" fill={square} />
      <path d="M19 13h18l9 9v27a3 3 0 0 1-3 3H19a3 3 0 0 1-3-3V16a3 3 0 0 1 3-3z" fill={doc} />
      <path d="M37 13v6a3 3 0 0 0 3 3h6z" fill={fold} />
      <rect x="21" y="26" width="16" height="3" rx="1.5" fill={mark} />
      <rect x="21" y="32" width="11" height="3" rx="1.5" fill={mark} opacity=".45" />
      <path
        d="M22.5 42.5l4.5 4.5 9-9.5"
        fill="none"
        stroke={mark}
        strokeWidth="3.6"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
      <path d="M50 5.5c.6 3.6 2 5 5.5 5.5-3.5.6-4.9 2-5.5 5.5-.6-3.5-2-4.9-5.5-5.5 3.5-.5 4.9-1.9 5.5-5.5z" fill={star} />
    </svg>
  );
}

/** 導覽列用：圖示 36px＋「金融 AI 工作台」20px 粗體紅＋「AI WORKBENCH FOR BANKING」11px（附錄 A） */
export function LogoLockup() {
  return (
    <span className="auth-lockup">
      <Logo size={36} />
      <span className="auth-lockup-text">
        <b>金融 AI 工作台</b>
        <small>AI WORKBENCH FOR BANKING</small>
      </span>
    </span>
  );
}
