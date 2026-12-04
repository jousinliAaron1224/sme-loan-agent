import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// 官方網站「AI 金融夥伴」（F-221）：掛在網址根目錄 /（後台在 /staff/）。
// 開發時（npm run dev，port 5174）把 /api 轉給本機後端；正式版由後端直接提供 build 後的 web/dist。
export default defineConfig({
  base: "/",
  plugins: [react()],
  server: {
    port: 5174,
    proxy: { "/api": "http://127.0.0.1:3300" },
  },
});
