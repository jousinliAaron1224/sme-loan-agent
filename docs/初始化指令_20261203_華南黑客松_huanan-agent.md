# 初始化：華南銀行黑客松 huanan-agent（第一份：文件＋骨架＋部署）

> 給 Claude Code：這是一個**全新的空專案**。這份文件是第一份，負責建立四份文件、可以跑起來的骨架，以及部署到團隊伺服器。題目還沒決定，選好題目後會有第二份「README 變更文件」補上題目規格。
> 1. 照下面的「產品背景」與規格，建立 README.md、PROGRESS.md、ARCHITECTURE.md、CLAUDE.md、scripts/check_architecture.py。
> 2. 寫計畫在 docs/plan-skeleton.md，照計畫接著做完第 2 節的 P0 功能；做完或遇到問題再停下來問我。
> 3. 推不出來、要我決定的，寫【待確認】，做完後一次列給我。
> 4. 標「工程預設」的選擇與數字之後可以討論，先照預設做。
> 5. 測試 ID 一律用 `T-HN-` 開頭、三位數流水號。
> 6. 在 PROGRESS 記錄「2026-12-03 初始化：四份文件、骨架、伺服器部署」。

---

## 產品背景

### 一句話
參加華南銀行黑客松商業競賽「AI Banking Agents｜AI 智慧銀行代理」賽道的作品：一個會**幫使用者把銀行事務辦完**的 AI Agent（自己決定下一步、呼叫工具查資料、算數字、填表單），不是只會聊天的客服。具體題目【待確認】，見第 8 節。

### 比賽資訊
| 項目 | 內容 |
|---|---|
| 賽道 | 1. AI Banking Agents｜AI 智慧銀行代理：探索 AI Agents 如何協助個人與企業使用銀行服務。範例方向：智慧金融助理、銀行業務流程自動化、個人化金融建議、智慧客戶服務 |
| 資料 | 華南**不提供** API 或內部資料，只能用公開資料集或自己生成的假資料 |
| 團隊 | 3 人（林峻丞＋2 位組員，GitHub 帳號與 email【待確認】） |
| AWS | 主辦提供暫時的 AWS Workshop Studio 帳號，12/1（二）21:00 到 **12/4（五）21:00**，到期全部清空。主要用途是 **Bedrock**（呼叫 Claude 等模型）。**不一定要用 AWS，評分不加減分**；AWS 規定裡面的服務不能開放給外部公開存取。臨時憑證可能幾小時就過期，要回去重新拿 |
| Kiro | AWS 的 AI 寫程式工具，2000 credits，**12/3（四）23:59 前要兌換**（這件事由人做，不是程式） |
| 交件 | **12/4（五）17:30 前**：① 3 分鐘以內的 Demo 影片（Loom 或 YouTube，「知道連結者可檢視」）② **GitHub repo 網址** ③ 一頁橫式簡報 PDF（現場 1 分鐘 pitch） |
| 現場 | 12/4 13:30–17:00 現場開發；17:30–19:30 Live Demo 與評審，三人都要在場。評審看產品構想、技術實作、創新價值；官方沒公布評分配分 |
| Demo 形式 | **現場用筆電跑**（最穩）；團隊伺服器上的線上版當備援，也讓組員隨時看進度 |

### 時程（倒數）
- 12/3 晚：骨架能在筆電跑、部署到伺服器（本文件）
- 12/3：決定題目 → 第二份變更文件 → 做核心功能
- 12/4 早上前：核心功能完成；Docker 映像檔、套件先下載好
- 12/4 16:30：開始錄影片、做 PDF；17:30 前交件

---

## 第 1 節：README 第 2 節「功能清單」（骨架階段）

> 這些功能與題目無關，任何第 1 賽道的題目都用得到。題目相關的功能會在第二份文件補上。

| # | 功能 | 優先 | 做好的定義 |
|---|---|---|---|
| F-01 | 一個指令跑起來 | P0 | 在乾淨的筆電上 `cp .env.example .env && docker compose up` 就能開 `http://localhost:3300` 看到畫面；README 有給組員的 Quickstart |
| F-02 | LLM 閘道 | P0 | 所有模型呼叫都經過同一個模組；用環境變數 `LLM_PROVIDER` 切換 `bedrock`／`anthropic`／`mock`；`mock` 不需要網路和金鑰，會回固定劇本（包含工具呼叫），讓整個流程能離線 demo |
| F-03 | Agent 迴圈與工具 | P0 | Agent 能依對話決定呼叫哪個工具、拿到結果再回覆；先做 3 個示範工具：查帳戶餘額、查近期交易、計算（例如月平均支出）。工具用註冊表管理，之後加新工具只要新增一個檔案 |
| F-04 | 假資料 | P0 | 用固定亂數種子產生的假銀行資料：個人客戶與中小企業客戶、帳戶、交易、貸款、簡易財報（數量**工程預設**：個人 20 位、企業 10 家、每戶 6 個月交易）。重跑結果一樣；資料檔放在 repo 內，看得懂、能手改 |
| F-05 | 對話介面＋Agent 步驟面板 | P0 | 左邊對話、右邊即時顯示 Agent 每一步（想做什麼、呼叫哪個工具、參數、結果摘要）。這是 demo 影片的重點畫面，要讓評審一眼看出「它在辦事」 |
| F-06 | 動作確認卡 | P0 | 會動到錢或送出申請的工具（例如轉帳、送件），一律先在畫面跳出確認卡，使用者按「確認」才執行；按「取消」Agent 要能接著處理 |
| F-07 | 伺服器部署 | P0 | 部署到團隊伺服器 ballast-server，伺服器本機 `curl http://127.0.0.1:3300` 有回應；有一支部署腳本可以重複執行（拉最新程式、重建、重啟）。規則見第 3 節 |
| F-08 | Demo 輔助 | P1 | 一鍵重置假資料與對話；畫面上能選「示範客戶」快速切換身分 |
| F-09 | 交件準備資料夾 | P1 | `docs/submission/` 放 demo 腳本草稿、pitch 一頁大綱、影片分鏡的空白範本 |

---

## 第 2 節：README 第 3 節「技術選擇與理由」（全部是工程預設）

| 項目 | 預設 | 理由 |
|---|---|---|
| 後端 | Python 3.12＋FastAPI | Agent 與財務計算用 Python 最快；Bedrock（boto3 Converse API）和 Anthropic SDK 都支援工具呼叫 |
| 前端 | Vite＋React＋TypeScript | 做步驟面板和確認卡這種互動畫面比較順 |
| 對外 port | 前端與 API 由同一個入口提供，只開 **3300** 一個 port | 筆電和伺服器用同一套設定；伺服器上 3000/3100/3200 已經被佔用 |
| 資料 | JSON 或 SQLite（Claude Code 挑一個，寫進 ARCHITECTURE） | 假資料量小，不需要資料庫服務 |
| 部署 | docker compose，compose 專案名 `huanan-agent` | 筆電與伺服器一致 |
| LLM | 預設 `bedrock`，備用 `anthropic`，離線 `mock` | Bedrock 是比賽給的免費額度；備用金鑰避免 Bedrock 出狀況時 demo 掛掉 |

Bedrock 的模型 ID 與 region 先做成環境變數，實際值【待確認】（要看 AWS 信裡附的說明 PDF）。

---

## 第 3 節：README 第 4 節「架構鐵律」

1. **所有模型呼叫都經過 LLM 閘道**，其他地方不能直接呼叫模型 SDK。
2. **`LLM_PROVIDER=mock` 時，整個 demo 流程要能完全離線跑完**（demo 保險）。
3. **動到錢或送出申請的動作一律要使用者在畫面上確認**，Agent 不能自己執行。
4. **不放金鑰與真實個資**：`.env` 不 commit，`.env.example` 只放欄位名稱；假資料裡的姓名、帳號、身分證字號都要明顯是假的。repo 預計公開給評審看（【待確認】），所以這條特別重要。
5. **伺服器部署不能動到其他服務**：
   - 伺服器上已經在跑 ballast（127.0.0.1:3000、3100）和 radar（127.0.0.1:3200），**不能停、不能改、不能共用它們的 compose 專案或資料夾**
   - 專案放在伺服器的 `~/huanan-agent`，compose 專案名 `huanan-agent`
   - port 只綁 `127.0.0.1:3300`，**不能綁 0.0.0.0**。部署前先確認 3300 沒被佔用；被佔用就換一個沒用的 port，並告訴我新的 port（我要改 Cloudflare 路由）
   - 對外網址由 Cloudflare Tunnel 提供：`huanan.brianbrooks.dev → http://127.0.0.1:3300`，路由和 Access 登入保護由我在 Cloudflare 設定。**不要用 `tailscale serve`，也不要自己開防火牆或對外 port**
6. **不在 AWS Workshop 帳號裡建立任何對外公開的資源**；AWS 只拿來呼叫 Bedrock。

---

## 第 4 節：README 第 5 節「驗收標準」

| 測試 ID | 測試名稱 | 通過條件 |
|---|---|---|
| T-HN-001 | mock 離線端到端 | `LLM_PROVIDER=mock`、斷網下，送出一句示範問題，Agent 至少呼叫 1 個工具並回覆 |
| T-HN-002 | 閘道唯一出口 | 除了閘道模組，程式碼裡找不到直接 import 模型 SDK 的地方（自動化檢查） |
| T-HN-003 | 確認卡攔截 | 呼叫需要確認的工具時，在使用者確認前不會改到任何資料 |
| T-HN-004 | 假資料可重現 | 用同一個種子產生兩次，內容完全相同 |
| T-HN-005 | 工具註冊 | 每個工具都有名稱、說明、參數 schema、是否需要確認；缺一個就測試失敗 |
| T-HN-006 | 沒有洩漏金鑰 | repo 裡沒有 `.env`、沒有看起來像金鑰的字串（自動化檢查） |
| T-HN-007 | 伺服器隔離 | 部署後 ballast 的 3000、3100 與 radar 的 3200 仍正常回應；`huanan-agent` 只監聽 127.0.0.1 |
| T-HN-008 | ARCHITECTURE 涵蓋 | `scripts/check_architecture.py` 通過 |

---

## 第 5 節：README 第 6–8 節

### 里程碑
- M1（12/3 晚）：F-01～F-07 完成，筆電與伺服器都跑得起來
- M2（12/3）：題目確定，第二份變更文件整合完
- M3（12/4 中午前）：題目核心功能完成，demo 腳本跑得通
- M4（12/4 17:30 前）：影片、GitHub、PDF 交件

### 明確不做
- 串接真實銀行 API 或真實資料
- 自己做帳號登入系統（伺服器版由 Cloudflare Access 擋；筆電版不需要）
- 部署到 AWS
- 手機 App

### 待決定
- **題目**（三選一或自訂）：① 中小企業貸款申請 Agent ② 對話式個人銀行助理 ③ 行員內部助理
- 組員的 GitHub 帳號與 email
- GitHub repo 要公開或私人（交件要給網址，預設公開，前提是沒有金鑰和真實個資）
- Bedrock 模型 ID 與 region
- 伺服器版要用哪個 LLM：Bedrock 臨時憑證會過期，預設伺服器先用 `mock` 或 `anthropic`

---

## 第 6 節：GitHub 與伺服器的操作

1. 在目前資料夾 `git init`，GitHub repo 名稱 `huanan-agent`。有 `gh` 而且已登入就用它建立（預設公開）；沒有就告訴我，我自己到網頁建。
2. 伺服器連線：`ssh brianlin142@ballast-server.local`（新 iMac 與伺服器在同一個網路）。伺服器是 Ubuntu，舊 iMac（Late 2015、i7、16GB），docker 已裝好。
3. 部署方式：伺服器上 `git clone` 到 `~/huanan-agent`，`.env` 由我手動放（不經過 git），用部署腳本啟動。
4. 部署完成後，在伺服器本機跑 T-HN-007，把結果告訴我。對外網址要等我在 Cloudflare 加好路由、而且 tunnel 已經啟動才會通。

---

## README 規格

README.md 依序寫這幾節：
0. 這是什麼（一段話）＋現況快照（目前做到哪）
1. 背景：使用者與使用情境；比賽作品要寫題目、評分重點、日期、demo 形式
2. 功能清單：`# ｜功能｜優先｜做好的定義`。P0 一定要有、P1 有時間再做、P2 先不做。「做好的定義」要具體到能寫成測試或 demo 腳本
3. 技術選擇與理由
4. 架構鐵律（不能違反的規則）
5. 驗收標準：`測試 ID｜測試名稱｜通過條件`
6. 里程碑
7. 明確不做
8. 待決定
9. 文件分工（下表）

| 文件 | 回答的問題 | 什麼時候改 |
|---|---|---|
| `README.md` | 產品**應該**長怎樣：規格、功能清單、決策、規則、現況快照 | 整合 README 變更時 |
| `PROGRESS.md` | **發生了**什麼：依日期的進度、整合時的判斷、待辦 | 每次工作 |
| `ARCHITECTURE.md` | 程式**現在**長怎樣：每個資料夾和檔案在做什麼、資料與儲存、元件怎麼接、每個流程經過哪些檔案 | 每次改到程式 |
| `CLAUDE.md` | 給 Claude Code 的工作規則 | 規則改變時 |
| `docs/plan-<主題>.md` | 接下來**怎麼做** | 寫計畫時 |

一個人只讀 README、PROGRESS、ARCHITECTURE，就要能知道程式的最新狀況。三份都要完整，不限長度，不要為了短而刪內容。同一件事只寫在一個地方，其他地方放連結。

PROGRESS.md：最上面寫現在在做什麼、下一步；接著是依日期倒序的紀錄；「整合時的判斷」記錄文件跟程式衝突時做了什麼決定、為什麼；最後是待辦。

## ARCHITECTURE 規格（完整，不限長度）

0. **開頭**：一句話、最後更新日期、對應的 commit（短 hash）。
1. **鳥瞰**：元件圖，每個元件寫出技術、版本、在哪個資料夾、負責什麼。
2. **目錄地圖**：列出 git 追蹤的**每一個資料夾和每一個檔案**。每個資料夾一張表，第一欄固定是**完整路徑加反引號**：

   ```
   ### backend/agent/
   這個資料夾做什麼：……

   | 路徑 | 用途 | 重點 |
   |---|---|---|
   | `backend/agent/` | Agent 迴圈與工具 | |
   | `backend/agent/loop.py` | Agent 主迴圈 | `run_turn()` 的步驟……；狀態：完成 |
   ```
   - 「重點」寫主要函式、類別、元件、API 路由、對外介面，以及狀態：假資料、假模型、替身、暫時做法、未完成都要標出來。
   - 只放資料、不放程式的資料夾，可以整個資料夾寫一列並標 `[整批]`，說明裡面放什麼、有幾份、怎麼產生。**程式碼不能用 `[整批]`。**
3. **資料與儲存**：每一種資料檔或資料表的名稱、用途、每個欄位與型別、由哪個程式寫入與讀取；檔案位置與檔名規則；**刻意不存的資料**。
4. **流程**：所有使用者看得到的功能和背景工作，每一步都寫出經過哪個檔案或函式。
5. **設定與外部服務**：每個設定檔、每個環境變數的**名稱**與用途（不寫值）、外部 API、模型供應商、部署方式（docker compose 的每個服務）、伺服器部署腳本。
6. **規則在哪裡強制**：README 的每條架構鐵律，對應到強制它的程式或測試。
7. **測試與評測**：每個測試檔測什麼、本機怎麼跑。

**更新規則**（也寫進 README 與 CLAUDE.md）：以下情況要在**同一個 commit** 更新 ARCHITECTURE.md，並更新開頭的日期和 commit：新增、刪除、改名或搬移任何資料夾或檔案；檔案的用途、主要函式、對外介面或狀態改變；資料格式改變；設定檔、環境變數、外部服務、部署設定改變；任何流程經過的檔案或函式改變；強制鐵律的程式或測試換位置。只改函式內部實作、以上都沒變，才不用更新。

## CLAUDE.md 規則

1. 收到 README 變更文件：整合進 README → 更新 PROGRESS → 寫計畫 → 接著實作。只有做完不知道下一步，或遇到問題時，才停下來問。
2. 程式跟文件衝突時以程式為準，記進 PROGRESS「整合時的判斷」。
3. 改到程式時照 ARCHITECTURE 的更新規則，commit 前跑 `python scripts/check_architecture.py`。
4. 已經在用的編號、ID、檔名、資料夾名、欄位名**不改名**；要改就新增，舊的標為停用。
5. 不在 repo 裡放金鑰或真實個資；`.env.example` 只放欄位名稱。
6. 本專案的架構鐵律（見 README 第 4 節）：LLM 閘道唯一出口、mock 可離線、動作要確認、伺服器部署不能動到 ballast 與 radar。
7. 時間很緊：比賽交件是 2026-12-04 17:30。遇到要取捨時，優先讓 demo 能穩定跑完。

## 檢查程式 `scripts/check_architecture.py`

```python
#!/usr/bin/env python3
"""檢查 ARCHITECTURE.md 的目錄地圖是否涵蓋 repo 裡每一個 git 追蹤的檔案與資料夾。

用法：在 repo 任何位置執行 `python scripts/check_architecture.py`；有問題時結束碼為 1。
格式：目錄地圖（標題含「目錄地圖」的那一節）裡的表格，第一欄是 `完整路徑`。
      資料夾一列的任一欄含 [整批] 時，該資料夾底下的檔案不用逐一列出（程式碼檔除外）。
"""
import re
import subprocess
import sys
from pathlib import Path, PurePosixPath

DOC_NAME = "ARCHITECTURE.md"
MAP_HEADING = "目錄地圖"
BULK_MARK = "[整批]"
CODE_EXT = {".py", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".go", ".rs",
            ".java", ".kt", ".rb", ".php", ".cs", ".c", ".cpp", ".h", ".sh", ".sql",
            ".vue", ".svelte"}
EXTRA_DOCS_GLOB = "docs/architecture/*.md"


def repo_root() -> Path:
    out = subprocess.run(["git", "rev-parse", "--show-toplevel"],
                         capture_output=True, text=True, check=True).stdout.strip()
    return Path(out)


def tracked_files() -> list[str]:
    out = subprocess.run(["git", "ls-files", "-z"], capture_output=True, check=True).stdout
    return [p for p in out.decode("utf-8").split("\0") if p]


def map_rows(text: str) -> list[list[str]]:
    rows, in_map, map_level = [], False, 0
    for line in text.splitlines():
        m = re.match(r"^(#+)\s", line)
        if m:
            level = len(m.group(1))
            if MAP_HEADING in line:
                in_map, map_level = True, level
                continue
            if in_map and level <= map_level:
                in_map = False
        if in_map and line.lstrip().startswith("|"):
            rows.append([c.strip() for c in line.strip().strip("|").split("|")])
    return rows


def main() -> int:
    root = repo_root()
    doc_paths = [root / DOC_NAME] + sorted(root.glob(EXTRA_DOCS_GLOB))
    if not doc_paths[0].exists():
        print(f"缺少 {DOC_NAME}")
        return 1
    rows = []
    for p in doc_paths:
        rows += map_rows(p.read_text(encoding="utf-8"))
    if not rows:
        print(f"{DOC_NAME} 找不到「{MAP_HEADING}」一節的表格")
        return 1

    listed, bulk = set(), set()
    for cells in rows:
        m = re.fullmatch(r"`([^`]+)`", cells[0]) if cells else None
        if not m:
            continue
        path = m.group(1).rstrip("/")
        listed.add(path)
        if any(BULK_MARK in c for c in cells):
            bulk.add(path)

    files = tracked_files()
    dirs = {str(d) for f in files for d in PurePosixPath(f).parents if str(d) != "."}

    def under_bulk(p: str) -> bool:
        return any(p.startswith(b + "/") for b in bulk)

    errors = []
    for d in sorted(dirs):
        if d not in listed and not under_bulk(d):
            errors.append(f"資料夾沒寫到：{d}/")
    for f in files:
        if f not in listed and not under_bulk(f):
            errors.append(f"檔案沒寫到：{f}")
        if f not in listed and under_bulk(f) and PurePosixPath(f).suffix.lower() in CODE_EXT:
            errors.append(f"[整批] 資料夾裡有程式碼，請逐檔列出：{f}")
    for p in sorted(listed):
        if not (root / p).exists():
            errors.append(f"寫到但已經不存在：{p}")

    if errors:
        print(f"{DOC_NAME} 跟程式不一致（{len(errors)} 項）：")
        print("\n".join("  - " + e for e in errors))
        return 1
    print(f"{DOC_NAME} 涵蓋全部 {len(files)} 個檔案、{len(dirs)} 個資料夾")
    return 0


if __name__ == "__main__":
    sys.exit(main())
```
