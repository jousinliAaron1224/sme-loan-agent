# README 變更 2026-12-04：主 repo 換成組員新開的 repo，把本 repo 的最新版本合併過去

> 給 Claude Code：這份主要是**搬家與合併的操作指示**，再加上少量 README 規定的改動（第 6 節）。
> 1. **先做第 1 節的前置確認**；新 repo 的網址與權限還沒到位，就停下來問我，不要猜網址。
> 2. 照第 2～5 節的順序做；第 4 節的衝突判斷原則要照做，判斷結果全部記進 PROGRESS「整合時的判斷」。
> 3. **推到新 repo 的 `main` 之前一定先停下來問我一次**（第 5.3 節）。這是會影響組員的動作。
> 4. 不刪任何東西：舊 repo、舊分支、舊 worktree 全部保留；不改舊 repo 的歷史；不用 `--force` 推送。
> 5. 第 6 節整合進新 repo 的 README（在新 repo 的 README 裡找對應章節；沒有就加在最後）；本文件最後搬到新 repo 的 `docs/changes/`。
> 6. 在新 repo 的 PROGRESS 記錄「2026-12-04 從 banking-agent-hackathon 合併進新主 repo」。
> 7. 這件事做完之前，先**暫停**其他進行中的工作（流程 C～F 的檢查、個人端設計），做完再回到新 repo 上繼續。

---

## 0. 背景

- 組員開了一個新 repo，裡面有客戶端（企業端）的最新程式，也有**我們舊 repo 的一部分東西**（可能是某個時間點複製過去的舊版本）。組員等一下會把它設成公開。
- 決定：**新 repo 當主 repo**（交件也用它）。本 repo（`brianlin142/banking-agent-hackathon`）的最新版本要合併進新 repo，兩邊的新東西都要保留。
- 分工不變：組員做企業端，我們做個人端與行員後台（流程 A～F）。

## 1. 前置確認（缺一項就停下來問我）

| 項目 | 怎麼確認 |
|---|---|
| 新 repo 網址 | 【待確認】我會貼給你 |
| 我有沒有推送權限 | `gh repo view <新repo> --json viewerPermission`，要是 `WRITE` 以上。沒有的話請我叫組員把我（`brianlin142`）加成 collaborator |
| 本 repo 乾淨 | `git status` 沒有未 commit 的改動；有就先 commit 成「搬家前的半成品」；`git worktree list`、`git branch` 記下來（不刪） |
| 本 repo 已推上舊 remote | `git push origin main`（一般推送）；打標籤 `pre-migration-20261204` 並推上去，當作回頭的點 |
| 組員現在有沒有在推 | 問我一聲「組員先暫停推 main 大約 30 分鐘」比較保險；不能暫停也沒關係，第 5 節會再同步一次 |

## 2. 盤點兩邊（只讀，不改）

1. 新 repo 加成第二個 remote：`git remote add team <新repo網址>`、`git fetch team`。
2. 看兩邊有沒有共同歷史：`git merge-base origin/main team/main`。
   - **有共同祖先**：一般合併即可。
   - **沒有**（組員是把檔案複製過去的）：合併時要用 `--allow-unrelated-histories`，而且衝突會很多，照第 4 節處理。
3. 列出新 repo 的結構與來源，寫成一張表放進 PROGRESS：
   - `git diff --stat origin/main team/main`；
   - 新 repo 裡**哪些檔案來自本 repo**（路徑相同或內容相近）、是本 repo 哪個時間點的版本（比對內容找最接近的 commit）、**組員複製後有沒有再改過**（`git log team/main -- <路徑>`）；
   - 哪些是**組員自己的**（企業端前後端、他的文件與設定）；
   - **同一份東西出現兩次**的地方：特別是本 repo 的 `frontend/src/partner/`（當初照抄組員的客戶端）跟新 repo 裡組員的原始客戶端程式。
4. 看新 repo 怎麼跑：它的 README、啟動方式、有沒有 Dockerfile／compose、port、技術版本。跟本 repo 的不一致之處列出來。

## 3. 合併前的安全檢查（新 repo 會公開）

1. **兩邊都掃秘密**，包括 git 歷史：`.env`、`.env.*`（`.env.example` 除外）、`*.pem`、`*.key`、AWS 金鑰樣式（`AKIA`、`ASIA` 開頭、`aws_secret_access_key`）、Anthropic 金鑰樣式（`sk-ant-`）、各種 token。有 `gitleaks` 就用，沒有就 `git log -p --all | grep -nE ...`。
2. **新 repo 的歷史裡如果有金鑰**：**不要自己改歷史**，停下來告訴我是哪個檔、哪個 commit、什麼類型的金鑰（不要印出值），由我跟組員決定是換金鑰還是重建 repo。這一項優先於其他所有步驟。
3. 確認新 repo 的 `.gitignore` 至少包含本 repo 的這些：`.env`、`.env.*`、`!.env.example`、`node_modules/`、`frontend/dist/`、`data/runtime/`、`data/cache/`、`data/private/`、`data/kb_cache/`、`.claude/`、`__pycache__/`、`.venv/`。
4. 真實個資：兩邊的示範資料姓名都要有「（虛構）」、證號要是 `FAKE-` 格式；組員那邊不符合的列出來給我，不要自己改組員的資料。

## 4. 合併（在新分支上做）

1. 從新 repo 的 main 開分支：`git switch -c merge/banking-agent team/main`。
2. 合併本 repo：`git merge origin/main`（沒有共同歷史就加 `--allow-unrelated-histories`），commit 訊息「合併 banking-agent-hackathon 最新版本（<短 hash>）」。
3. **衝突的判斷原則**：

| 情況 | 用誰的 | 說明 |
|---|---|---|
| 來自本 repo、組員複製後**沒改過**的檔案 | **本 repo 的最新版** | 組員那份只是舊版本 |
| 來自本 repo、組員複製後**有改過**的檔案 | **手動合併**，兩邊的改動都留 | 看組員改了什麼（`git log -p team/main -- <檔>`）；判斷不了就列給我 |
| 組員自己的檔案（企業端） | **組員的** | 我們不改組員的功能 |
| 重複的客戶端程式（本 repo `frontend/src/partner/` vs 組員原始程式） | **只留一份**：以新 repo 實際在用的那份為準 | 本 repo 照抄時做的調整（路徑、`.partner-root` 樣式限縮、頁首「行員登入」「回入口」、`/api/partner` 前綴）如果新 repo 的版本沒有，補到留下的那份；另一份刪掉前先列給我確認 |
| 設定與部署（`Dockerfile`、`compose.yaml`、`package.json`、`requirements*.txt`、`vite.config.*`） | **手動合併** | 兩邊需要的套件都要在；版本衝突取較新且兩邊都能跑的；port 與 compose 專案名照第 6 節 |
| `README.md`、`PROGRESS.md`、`ARCHITECTURE.md`、`CLAUDE.md` | **本 repo 的為主體**，組員的內容整段搬進來 | README：組員的產品說明放進一個新章節「企業端（組員）」，或原檔改名 `docs/enterprise/README.md` 再從 README 連過去；PROGRESS：兩邊紀錄都留，依日期排；ARCHITECTURE：照新的檔案結構**重寫目錄地圖**；CLAUDE.md：保留本 repo 規則，組員有的規則併進去 |
| 兩邊都有的資料（客戶、商品） | **不合併成一份**，兩邊各自的資料夾都留 | 之後個人端要用李老闆時再對齊；現在只確認不會互相覆蓋（檔名、ID 不衝突） |

4. 合併完跑全部檢查：`bash scripts/run_checks.sh`（含 `check_architecture.py`）、`npm run build`、組員那邊如果有測試或建置指令也要跑。**全部通過才往下**；壞掉的修好，修不了就列給我。
5. 本機用 docker compose 起來，瀏覽器走一次：入口頁 → 客戶端（企業端）主流程 → 行員登入 → 理專（流程 B）→ RM（流程 A）→ 法遵（流程 C）各點一下，確認沒有 404 或空白頁，console 沒有錯誤。

## 5. 推上新 repo

1. `git fetch team`，如果組員在這段時間又推了新的，**再合併一次** `team/main` 到你的分支，再跑一次第 4.4 節的檢查。
2. 把分支推上去：`git push team merge/banking-agent`；可以的話開 PR（`gh pr create --repo <新repo> --base main --head merge/banking-agent`），PR 說明列：合併了什麼、衝突怎麼判斷的、刪了哪些重複檔、檢查結果。
3. **停下來問我**：「可以合進新 repo 的 main 了嗎？」我確認後再合併（PR merge，或 `git push team merge/banking-agent:main` 的一般推送；不能 fast-forward 就先再合一次，**不用 force**）。
4. 合進去之後，本機改成以新 repo 為主：`git remote rename origin old`、`git remote rename team origin`、`git switch main && git pull`。舊 repo 不再推新東西。
5. 舊 repo（`brianlin142/banking-agent-hackathon`）的 README 最上面加一行：「本專案已搬到 <新 repo 網址>，這裡停止更新。」只推這一個 commit 到舊 repo。

## 6. README 規定的改動（整合進新 repo 的 README）

| 現有內容 | 改成 | 原因 |
|---|---|---|
| GitHub repo：`https://github.com/brianlin142/banking-agent-hackathon` | 新 repo 網址【待確認】；交件也用這個 | 新 repo 當主 repo |
| 客戶端是組員另一個 repo，本 repo 用快照或照抄整合（README 第 19 節，F-210～F-216） | 客戶端（企業端）跟行員端在**同一個 repo**。F-211 快照與鎖定檔、F-212 同步腳本**標為停用**（編號保留）；F-210 入口頁、F-213 伺服器提供客戶端、F-214 對接測試照舊 | 不用再跨 repo 同步 |
| 分工：組員做客戶端 | 組員做**企業端**；我們做**個人端**與**行員後台**（流程 A～F） | 產品方向調整 |
| 部署：ballast-server `~/banking-agent-hackathon` 從舊 repo `git pull` | 伺服器改從新 repo 拉（第 7 節）；**compose 專案名 `banking-agent-hackathon`、port `127.0.0.1:3300`、子網域 `banking-agent.brianbrooks.dev` 都不改** | 改專案名會在伺服器上多開一組容器；不動其他專案（鐵律 5） |

新 repo 的 CLAUDE.md 要保留本 repo 的規則（變更文件流程、ARCHITECTURE 更新規則、不讀 `.env`、每次 commit 前跑檢查、不碰伺服器上的其他專案）。

## 7. 伺服器改成從新 repo 部署（合併進 main 之後才做）

1. 新 repo 公開之後，伺服器可以直接用 https 拉，不用 deploy key；還沒公開就先不要切，停下來問我。
2. 在伺服器上：`cd ~/banking-agent-hackathon`、`git remote set-url origin <新repo網址>`、`git fetch origin`、`git reset --keep origin/main`（工作目錄有本機改動就停下來問我，不要 `--hard`）。**資料夾名稱不改**，`.env` 不動。
3. `scripts/deploy.sh`、`scripts/deploy_remote.sh` 預設的 `REPO_URL` 改成新網址。
4. 照舊部署（`deploy.sh`），確認 `/api/health` 的版本是新 repo 的最新 commit、`https://banking-agent.brianbrooks.dev` 能開入口頁、客戶端與行員端都正常；`scripts/check_server_isolation.sh`（T-HN-007）通過，ballast 與 radar 照常。

## 8. 回報給我

一張表：

| 項目 | 結果 |
|---|---|
| 兩邊有沒有共同歷史 | |
| 秘密掃描（兩邊、含歷史） | |
| 衝突檔案數；手動合併的檔；刪掉的重複檔 | |
| 檢查與測試（我們的、組員的） | |
| 本機瀏覽器走一次 | |
| 推上新 repo（分支／PR 網址） | |
| 伺服器切換與部署 | |
| 還需要我或組員決定的事 | |
