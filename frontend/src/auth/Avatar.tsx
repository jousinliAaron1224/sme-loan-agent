// 頭像圓圈：底色＝avatar_color，字＝姓名第一個字（照法巴版 R.avatar）
import { initial } from "./rules";
import "./auth.css";

export function Avatar({ name, color, size = "md" }: { name: string; color?: string; size?: "sm" | "md" | "lg" }) {
  return (
    <span className={`auth-avatar auth-avatar-${size}`} style={{ background: color || "var(--brand)" }} aria-hidden="true">
      {initial(name)}
    </span>
  );
}
