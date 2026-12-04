#!/usr/bin/env bash
# 在筆電執行：透過 ssh 叫伺服器部署（第一次會先 git clone）。
# 用法：bash scripts/deploy_remote.sh
# 可用環境變數覆寫：DEPLOY_HOST（預設 brianlin142@ballast-server.local）、REPO_URL
set -euo pipefail

HOST="${DEPLOY_HOST:-brianlin142@ballast-server.local}"
REPO_URL="${REPO_URL:-https://github.com/jousinliAaron1224/sme-loan-agent.git}"  # 12/4 主 repo 搬到團隊 repo
DIR='~/banking-agent-hackathon'

ssh "${HOST}" "set -e
  if [ ! -d ${DIR}/.git ]; then git clone ${REPO_URL} ${DIR}; fi
  cd ${DIR} && bash scripts/deploy.sh"
