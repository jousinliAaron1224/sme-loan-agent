# 給 Claude Code：接續完成流程 C～F（中斷的子代理工作）

上一輪你同時開了好幾個平行子代理做流程 C（法遵）、D（行銷）、E（投研）、F（客服品質），做到一半我的 token 用完，整個停掉了。這段時間我的組員也在改網站。請照下面的順序接著做。

## 背景：產品方向改了（重要）

我們發現題目理解錯了：這個比賽的產品應該是給**華南銀行的客戶**用的（個人散戶與企業客戶），不是只給華南內部行員。組員正在把網站改成以客戶端為主。
**流程 A～F（行員工作台、法遵、行銷、投研、客服品質）全部保留，改當「加分項」的行員後台功能**。所以 C～F 要放的位置，要照網站**最新的結構**來決定，不是照當初變更文件寫的導覽與首頁。

## 第 1 步：同步最新狀態（先做，不要跳過）

1. `git status`、`git stash list`、`git worktree list`、`git branch -a`：看本機有沒有沒 commit 的改動、還在的 worktree（`.claude/worktrees/agent-*`）、沒合併的分支（`worktree-agent-*`）。**什麼都不要刪**。
2. `git fetch origin` 後把 `origin/main` 合進來（有本機改動就先 commit 成一個「中斷前的半成品」commit，或 stash，再合）。我在 12:06 看 GitHub，最新的 commit 是 `f3bccd8`（09:26，流程 F 前端），**組員的改動還沒出現在 GitHub**。如果你同步後還是沒有看到組員的新 commit，先問我一句「組員推了沒」，但第 3 步的**後端工作不用等**，可以先開始。
3. 衝突的處理：客戶端相關的檔案（組員改的）**以組員的版本為準**；C～F 自己資料夾裡的檔案以我們的版本為準；兩邊都改到的共用檔（`App.tsx`、`router.ts`、導覽、首頁、`main.py`、`roles.py`）手動合併，保留兩邊的功能，判斷記進 PROGRESS「整合時的判斷」。

## 第 2 步：盤點中斷的半成品

1. 對每個沒合併的 worktree 或分支：`git log main..<分支>`、`git diff --stat main...<分支>`，再加上 worktree 裡**沒 commit 的改動**（`git -C <worktree> status`）。
2. 判斷每一份：**能用就救回來**（commit → 跑那個子代理負責的測試 → 通過就合併），壞掉或做太少就放棄（分支留著不刪，PROGRESS 記一行）。不要從頭重寫已經做好的部分。
3. 在 PROGRESS 最上面寫一張表：`流程｜子代理｜狀態（已合併／救回／放棄／沒開始）｜還缺什麼`。

依 GitHub 上 `f3bccd8` 的狀態，我知道的是（以你實際盤點為準）：

| 流程 | 已合併 | 還沒做（或在半成品裡） |
|---|---|---|
| C 法遵 | 第 0 步、① 資料與知識庫、② 規則與文件處理、④ 前端 | **③ Agent、工具、API、mock 劇本**（`api_compliance.py`、`workflows/compliance_review.py`、`reg_change.py`、`llm/providers/mock_compliance.py`、`tools/` 新工具）；**F-122 共用法遵關卡 `POST /api/compliance/reviews`（已改 P0）**；前端 `cpApi.ts` 目前接 mock，要接真 API；測試 T-HN-071、076、080～090 |
| D 行銷 | 第 0 步（角色、帳號、路由、空殼頁 `MarketingPage.tsx`） | ① 資料、② 規則與計算、③ Agent／工具／API／劇本、④ 前端（全部） |
| E 投研 | 第 0 步（空殼頁 `ResearchPage.tsx`） | ①②③④ 全部 |
| F 客服品質 | ② 前端（`?demo=1` 用 mock） | **① 後端**（`data/service_qa/`、`backend/app/service_qa/`、工具、`workflows/service_qa.py`、`api_service_qa.py`、mock、T-HN-119～125）；前端 `serviceQaApi.ts` 接真 API |

規格都在 `docs/changes/README變更_20261204_{法遵檢核,行銷企劃,投研報告,客服品質}Agent.md` 與 `docs/plan-{compliance,marketing,research,service-qa}.md`，子代理分工也寫在各變更文件最後一節。

## 第 3 步：讀新結構，決定 C～F 放哪裡

1. 讀最新的 README、PROGRESS、ARCHITECTURE，以及 `git log f3bccd8..HEAD`、`git diff --stat f3bccd8..HEAD`，搞清楚組員把網站改成什麼樣子：客戶端的入口、行員端還在不在、登入與角色怎麼分、導覽與首頁現在長怎樣。
2. 放置原則：
   - 客戶端是主產品；行員端（A～F）是**另外一個入口**（例如「行員登入」或「後台」），跟著組員的設計走。
   - **不要搬動或改名組員的檔案與路由**；C～F 留在自己的資料夾（`backend/app/compliance/` 等、`frontend/src/compliance/` 等）與自己的路由，只改接入點（導覽、首頁入口、角色表）。
   - 如果組員把行員端的導覽、首頁海報、角色移掉了，只在**行員端**補回 C～F 需要的部分，不碰客戶端。
   - 有跟客戶端自然相接的地方可以記進 PROGRESS 的待辦，但**這一輪先不做**（例如：客戶在客戶端看到的月報就是 E 發布的客戶版）。
3. 放法不確定時，問我一個問題就好，其他照預設做。

## 第 4 步：用平行子代理做完剩下的部分

**token 很有限**，請這樣省：

- 同時最多 **4 個**子代理，每個用自己的 worktree，**只改自己那一欄的檔案**（同變更文件的分工表）。
- 每個子代理的 prompt 只給它需要讀的東西：對應變更文件的那幾節＋計畫檔＋介面約定檔（`types.py`、`types.ts`），**不要讓它讀整個 repo 或整份 README**。
- 子代理回報要短：改了哪些檔、測試結果、還缺什麼。

**第一波（現在就開，彼此不相依）**：

| 子代理 | 工作 |
|---|---|
| ① C③ | 流程 C 的 Agent、工具、API、mock 劇本、F-122 共用關卡、`cpApi.ts` 接真 API；T-HN-071、076、080～090 |
| ② F① | 流程 F 後端全部；`serviceQaApi.ts` 接真 API；T-HN-119～125 |
| ③ D①② | 流程 D 的資料與規則計算（不依賴 C）；T-HN-093～098 |
| ④ E①② | 流程 E 的資料與計算規則（不依賴 C）；T-HN-107～112、117 |

**第二波（C③ 合併後再開，因為要用 F-122）**：D③④、E③④（同樣最多 4 個）。

合併順序：C③ → F① → D①② → E①② → 第二波。每合併一個：先 `git pull --rebase origin main`（組員可能又推了）→ 跑 `bash scripts/run_checks.sh`、`npm run build`、`python3 scripts/check_architecture.py` → 通過才 push。

## 時間與優先順序（交件 17:30）

- 優先順序：**C 能完整 demo** ＞ **F 能完整 demo** ＞ D ＞ E。
- **15:00** 還沒開始的部分就不開始；**15:30** 之後只修錯、不加功能。
- 做不完的模組不要留壞掉的畫面：前端維持 `?demo=1` 的 mock 版本可以看，或入口標「建置中」，二選一，記進 PROGRESS。
- 客戶端（組員的主產品）如果需要你幫忙或跟你衝突，**以客戶端為優先**，先停下來問我。

## 收尾

1. 部署到 ballast-server（`scripts/server_update.sh`），確認 `/api/health` 版本是最新 commit。
2. 更新 ARCHITECTURE（新檔案、新 API、新資料檔）、PROGRESS（盤點表、每波結果、整合時的判斷）。
3. 回報給我一張表：`流程｜能 demo 嗎（真 API／mock／建置中）｜入口在哪裡（網址或路由）｜還缺什麼`。
