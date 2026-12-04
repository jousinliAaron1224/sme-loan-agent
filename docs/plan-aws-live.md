# 計畫：AWS 實機串接（F-41～F-47、實機 A～F）

來源：[docs/changes/README變更_20261204_AWS實機串接.md](changes/README變更_20261204_AWS實機串接.md)。時間盒：15:30 前 F-41、F-42、實機 A、E、F；16:00 前實機 B、C、D；16:00 後不改程式。（**第二份已拿掉時間盒**，唯一硬限制是 Workshop 環境 21:00 關閉；見下面「第二份」）

- 子代理 W1：F-42（provider 穩定性）、F-43（`BEDROCK_MAX_TOKENS`）、T-HN-210～213（假 client）。
- 子代理 W2：F-41 `scripts/llm_smoke.py`、F-46 demo 腳本的錄影前檢查。
- 子代理 W3：README／PROGRESS 整合今天累積的變更文件（UIUX 一～三、AI 小幫手、引導式工作頁、企業端收件、本份的第 1～4、7、8 節），編號照 UIUX 第三份第 1 點的總表。
- 主代理：Brian 說「`.env` 填好了」後跑實機 A～F（每項一次，同劇本最多 2 次；不讀 `.env`，只跑 `aws_check.py`）；伺服器不動（鐵律 37；這裡原本寫 38，照 UI／UX 第四份的編號總表改回 37）。

## 第二份（us-west-2＋Opus 5.5；[docs/changes/README變更_20261204_AWS實機串接_第二份.md](changes/README變更_20261204_AWS實機串接_第二份.md)）

設定：us-west-2、Claude Opus 5.5、`BEDROCK_MODEL_ID=us.anthropic.claude-opus-5-5`（推論 ID，`llm_smoke.py` 已通過）、`GUIDE_LLM_PROVIDER=mock`。不換模型；慢不算失敗（影片剪掉等待），只有出錯或步數用完才算失敗。時間盒拿掉，唯一硬限制：Workshop 環境 12/4 21:00 關閉。不讀 `.env`，要知道狀態就跑 `aws_check.py`；要改 `.env` 就告訴 Brian 改哪一行。伺服器不動（鐵律 37）。

照第二份第 4 節的順序（每項做完記進 PROGRESS，最後一起寫進 README 12.9.4）：

| 順序 | 步驟 | 狀態 |
|---|---|---|
| 4.0 | `git pull`；PROGRESS 的 F-41／F-42／F-43／F-46 改成完成並附 commit | 完成（F-41、F-46 `7aadcf6`；F-42、F-43 `d1ff5e6`，合併 `0d7b040`） |
| 4.1 | 實機 A：`aws_check.py` | 完成：憑證、Bedrock、Transcribe、Comprehend 可用；S3、Guardrails 未設定 → 實機 D 後六項全部可用 |
| 4.2 | F-41 實跑：`llm_smoke.py` | 完成：通過，3.2 s／1.4 s／1.6 s |
| 4.3 | 實機 E：重啟 → `/api/partner/health`；企業端（企業貸款、企業開戶、薪資轉帳）；後台流程 B、流程 A；官網小幫手 F-45 | 企業端、流程 B（122 s）、流程 A（182 s）完成；「擔保品是什麼？」回「查不到」記為待改進（不改程式）；F-45 小幫手**進行中**（`GUIDE_LLM_PROVIDER` 已清空） |
| 4.4 | 實機 F：`AWS_SESSION_TOKEN` 暫時改錯 → 退回 mock → 改回 | 進行中 |
| 4.5 | 實機 D：`aws_setup.py`（bucket 在 us-west-2、Guardrail 跨區 `us.`）→ Brian 加 `S3_BUCKET`、Guardrail 兩項、`CLOUD_MODE=aws` → 繁中 3 類 → 流程 B 再跑看 `GR-OUTPUT` | 完成：bucket＋Guardrail（版本 1）建好；繁中三類效果可接受，F-47 不做；流程 B 第 2 次 122 s、Guardrails 兩輪 NONE（Opus 第一版沒寫「一定會回本」，沒觸發 GR-OUTPUT） |
| 4.6 | 實機 B：上傳 `statement_wang.png` 判讀，跟 `data/demo/fixtures/statement_wang.json` 比對 | 進行中：第一次 69 s、跳出核對卡，逐筆比對另一個子代理在做 |
| 4.7 | 實機 C：Transcribe（要 `data/demo/meeting_wang.m4a`） | 跳過：錄音檔不存在（要錄請照 `docs/submission/meeting-script.md`；進不進 git 待決定） |
| 4.8 | 實機 G：Comprehend 情緒（依賴實機 C 的逐字稿；`zh-TW` 不支援就 `CLOUD_DISABLE=comprehend`） | 跳過：沒有錄音檔 → 沒有逐字稿 |
| 4.9 | 收尾：README 12.9.4 表、ARCHITECTURE（bedrock_provider、第 5 節、開頭）、`docs/aws-setup.md` 第 2、3 節、`demo-script.md` 加兩行、`run_checks.sh` 全過 → commit＋push | 文件已更新（子代理）；commit 由主代理做 |
