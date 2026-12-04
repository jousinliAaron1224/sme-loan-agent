#!/usr/bin/env bash
# T-HN-007 伺服器隔離：在伺服器上執行。
# 檢查 ballast（3000、3100）與 radar（3200）仍正常回應，且本專案只監聽 127.0.0.1。
# 用法：bash scripts/check_server_isolation.sh   （結束碼 0 = 通過）
set -uo pipefail

PROJECT=banking-agent-hackathon
PORT="${HOST_PORT:-3300}"
fail=0

for p in 3000 3100 3200; do
  code=$(curl -s -o /dev/null -m 5 -w '%{http_code}' "http://127.0.0.1:${p}/" || true)
  if [[ "${code}" == "000" ]]; then
    echo "FAIL 127.0.0.1:${p} 沒有回應"; fail=1
  else
    echo "OK   127.0.0.1:${p} 回應 HTTP ${code}"
  fi
done

for project in ballast product-intel-radar; do
  n=$(docker ps --filter "label=com.docker.compose.project=${project}" --format '{{.Names}}' | wc -l)
  echo "INFO ${project} 執行中的容器：${n}"
  [[ "${n}" -gt 0 ]] || { echo "FAIL ${project} 沒有容器在跑"; fail=1; }
done

code=$(curl -s -o /dev/null -m 5 -w '%{http_code}' "http://127.0.0.1:${PORT}/api/health" || true)
if [[ "${code}" == "200" ]]; then echo "OK   ${PROJECT} 127.0.0.1:${PORT}/api/health 200"; else echo "FAIL ${PROJECT} 健康檢查 HTTP ${code}"; fail=1; fi

ports=$(docker compose -p "${PROJECT}" ps --format '{{.Ports}}')
echo "INFO ${PROJECT} 容器 port：${ports}"
if echo "${ports}" | grep -Eq '(0\.0\.0\.0|\[::\]|:::)[0-9]*:?[0-9]*->'; then
  echo "FAIL ${PROJECT} 有 port 綁到所有介面"; fail=1
fi
listen=$(ss -ltnH "sport = :${PORT}" | awk '{print $4}' | sort -u | tr '\n' ' ')
echo "INFO port ${PORT} 監聽位址：${listen}"
if echo "${listen}" | grep -Eqv '^(127\.0\.0\.1:[0-9]+ ?)+$'; then
  echo "FAIL port ${PORT} 不只監聽 127.0.0.1"; fail=1
else
  echo "OK   port ${PORT} 只監聽 127.0.0.1"
fi

[[ ${fail} -eq 0 ]] && echo "T-HN-007 通過" || echo "T-HN-007 失敗"
exit ${fail}
