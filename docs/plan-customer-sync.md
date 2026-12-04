# 計畫：客戶端對接（F-210～F-216）

來源：[docs/changes/README變更_20261204_客戶端對接.md](changes/README變更_20261204_客戶端對接.md)。客戶端 repo：`https://github.com/jousinliAaron1224/sme-loan-agent`（公開，main，12:00 版 commit `7b59d45`）。

## 0. Brian 的決定（12/4 13:20，覆蓋變更文件第 6、7 節與鐵律 28）

客戶端 repo 有自己的 FastAPI 後端（`service` 模式），前端直接打 `/api/*`，不能當靜態快照掛在 `/customer/`。Brian 決定：**把組員的程式照抄進本 repo，成為主網站的一部分**（不另開容器、不做唯讀快照）。

- 後端搬到 `backend/app/partner/`（他的 package 也叫 `app`，會撞名）；API 掛在 `/api/partner/...`（他的 `/api/x` → `/api/partner/x`）。
- 模型呼叫改走本 repo 的 LLM 閘道（鐵律 1）；他的 mock 劇本接進本 repo 的 mock provider。
- `/api/partner/*` 不需要行員登入（客戶端），列為鐵律 17 的公開例外。
- 前端搬到 `frontend/src/partner/`，路由 `#/customer`（不用登入）；資料搬到 `data/partner/`。
- 入口頁 `#/`（F-210）：「我是客戶」→ `#/customer`、「行員登入」→ `#/login`。
- F-211（快照）、F-212（同步腳本）、F-213 的 `/customer/` 靜態掛載：改成「照抄」後不需要，停用（編號保留）。組員之後的更新：Brian 說「整合客戶端」時再照抄一次（比對來源 commit，記在 `data/partner/SOURCE.md`）。

## 1. 子代理

| 子代理 | 負責 | 只能改 |
|---|---|---|
| P1 後端 | 搬後端與資料、接本 repo 閘道、router、mock、測試 | `backend/app/partner/**`、`data/partner/**`、`backend/app/llm/providers/mock_partner.py`、`backend/tests/test_partner*.py` |
| P2 前端 | 搬前端成 `CustomerApp` 元件 | `frontend/src/partner/**` |
| 主代理 | 入口頁、路由、`main.py`（include_router、公開例外、重置）、`mock_provider.py` 分派、Dockerfile、文件 | 其餘 |
