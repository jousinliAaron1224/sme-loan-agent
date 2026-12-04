import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// 開發時（npm run dev，port 5173）把 /api 轉給本機後端；正式版由後端直接提供 build 後的檔案
// 後台掛在 /staff/（F-220；官網在 /）；API 仍在根目錄 /api
export default defineConfig({
  base: "/staff/",
  plugins: [react()],
  server: {
    port: 5173,
    proxy: { "/api": "http://127.0.0.1:3300" },
  },
});
