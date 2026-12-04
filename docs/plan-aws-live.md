# 計畫：AWS 實機串接（F-41～F-47、實機 A～F）

來源：[docs/changes/README變更_20261204_AWS實機串接.md](changes/README變更_20261204_AWS實機串接.md)。時間盒：15:30 前 F-41、F-42、實機 A、E、F；16:00 前實機 B、C、D；16:00 後不改程式。

- 子代理 W1：F-42（provider 穩定性）、F-43（`BEDROCK_MAX_TOKENS`）、T-HN-210～213（假 client）。
- 子代理 W2：F-41 `scripts/llm_smoke.py`、F-46 demo 腳本的錄影前檢查。
- 子代理 W3：README／PROGRESS 整合今天累積的變更文件（UIUX 一～三、AI 小幫手、引導式工作頁、企業端收件、本份的第 1～4、7、8 節），編號照 UIUX 第三份第 1 點的總表。
- 主代理：Brian 說「`.env` 填好了」後跑實機 A～F（每項一次，同劇本最多 2 次；不讀 `.env`，只跑 `aws_check.py`）；伺服器不動（鐵律 38）。
