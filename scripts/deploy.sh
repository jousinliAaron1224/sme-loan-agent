#!/usr/bin/env bash
# 在伺服器（ballast-server）上執行：拉最新程式 → 重建 → 重啟 → 健康檢查（F-07）。可以重複執行。
# 用法：cd ~/banking-agent-hackathon && bash scripts/deploy.sh
# 規則（架構鐵律 5）：只動 compose 專案 banking-agent-hackathon；port 只綁 127.0.0.1；不碰 ballast / radar。
set -euo pipefail

PROJECT=banking-agent-hackathon
cd "$(dirname "$0")/.."

PORT=3300
if [[ -f .env ]]; then
  value=$(grep -E '^HOST_PORT=' .env | tail -1 | cut -d= -f2- | tr -d '[:space:]"' || true)
  [[ -n "${value}" ]] && PORT="${value}"
fi
echo "==> 專案 ${PROJECT}，port 127.0.0.1:${PORT}"

# 1. port 被別的服務佔用就停下來（自己的容器佔用是正常的）
listening() {
  if command -v ss >/dev/null; then ss -ltnH "sport = :$1" | grep -q .; else lsof -nP -iTCP:"$1" -sTCP:LISTEN >/dev/null 2>&1; fi
}
if listening "${PORT}"; then
  if ! docker compose -p "${PROJECT}" ps --format '{{.Ports}}' 2>/dev/null | grep -q ":${PORT}->"; then
    echo "!! port ${PORT} 已經被其他服務佔用。請在 .env 設 HOST_PORT=<沒用到的 port>，並更新 Cloudflare 路由。" >&2
    exit 1
  fi
fi

# 2. 拉最新程式
git pull --ff-only

# 2.5 F-258：.env 沒有 AUTH_SECRET 就補一組（只在沒填時寫入、不輸出值），重建容器後登入 token 照樣有效
touch .env
grep -q '^AUTH_SECRET=.\+' .env || echo "AUTH_SECRET=$(openssl rand -hex 32)" >> .env

# 3. 重建並重啟（只影響本專案）
docker compose -p "${PROJECT}" up -d --build --remove-orphans

# 4. 健康檢查
for i in $(seq 1 30); do
  if curl -fs "http://127.0.0.1:${PORT}/api/health" 2>/dev/null; then
    echo
    echo "==> 部署完成：http://127.0.0.1:${PORT}（$(git rev-parse --short HEAD)）"
    exit 0
  fi
  sleep 2
done
echo "!! 健康檢查失敗，最近的 log：" >&2
docker compose -p "${PROJECT}" logs --tail 50 >&2
exit 1
