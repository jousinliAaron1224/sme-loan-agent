# 模組怎麼接引導式工作頁（F-290～F-295 子代理用）

只讀這份＋變更文件（`docs/changes/README變更_20261204_後台改成引導式工作頁.md`）自己模組那一節（7.x）。鐵律編號實際是 **35（不顯示程式碼）、36（步驟由人推進）**，變更文件寫 34～35。

## 只能改的檔

- `backend/app/<module>/guided.py`（新）、`frontend/src/<module>/guided.tsx`（新）、`backend/tests/test_guided_<module>.py`（新）
- `backend/app/llm/providers/mock_guided.py` 與 `backend/app/guided/labels.py` 裡**自己模組那段**（`# ── 模組 ──` 之間）
- 不改 `backend/app/guided/`、`frontend/src/guided/` 的共用檔、不改 `main.py`。缺功能 → 回報主代理。

## 後端：`backend/app/<module>/guided.py`

```python
from ..guided.engine import BaseFlow, Task, GuidedError
from ..llm.providers import mock_guided

class WealthFlow(BaseFlow):
    module = "wealth"              # 步驟 id／標題在 labels.STEPS["wealth"]，不要另寫
    final_label = "送主管覆核"
    def load(self, subject_id, user) -> dict: ...        # 讀既有 store；找不到 raise KeyError → 404
    def title(self, ctx) -> str: ...                     # 例「王建民（虛構）」
    def components(self, step, ctx) -> list: ...         # 只用白名單元件（格式見下）
    def summary(self, step, ctx) -> str: ...             # 完成後一行，≤ 30 字
    def can_next(self, step, ctx) -> bool: ...           # 必填完成才 True（否則按鈕灰、後端回 error）
    def stop(self, step, ctx): ...                       # 停止：("KYC 已於 … 到期，需先重做 KYC", [{"label": "通知客戶重做 KYC", "event": "accept", "value": {...}}]) 或 None
    def inputs(self, step, ctx): ...                     # 這步結果依賴的值；跟確認當時不同 → 後面步驟 stale
    def prepare(self, step, ctx):                        # 「AI 先跑」：進入 step 前依序跑，每段一個 Task
        yield Task("get_client_profile", lambda: run_tool(...))   # fn 回中文結果摘要 → 「AI 做了什麼」
    def say(self, step, ctx): return mock_guided.say("wealth", step, ctx)       # (提問, [選項])
    def recap(self, step, ctx): return mock_guided.recap("wealth", step, ctx)   # 下一步後的總結句
    def answer(self, text, ctx): return mock_guided.wealth_answer(text, ctx)    # 打字發問（不推進）
    def on_event(self, event, value, ctx): ...           # field／select／answer／accept／reject：只改 ctx，**不呼叫模型**
    def submit(self, ctx) -> str: ...                    # 最後一步：呼叫既有送出 API／工具，回一句話

FLOW = WealthFlow()   # 名稱固定 FLOW，共用 router 會自動找到
```

- **呼叫既有引擎、工具，不複製邏輯**。工具用 `app.tools.registry` 或模組既有函式；`Task.fn` 裡呼叫，回傳既有的 `summary`。
- `Task(tool, fn, activity="第 12／24 檔", eta_seconds=20, basis=[{"code": "R-W02", "title": "…", "doc_id": "KB-POL-03", "highlight": "KB-POL-03-04"}])`。工具名只拿來查 `labels.TOOLS` 中文；沒對照就在 `labels.py` 自己段落補 `(名稱, 正在做什麼)`，不然畫面顯示「處理中」。
- 對話選項按鈕送 `select`，`value = {"option": "退休提領", "step": "purpose"}`；元件送的 `value` 一律帶 `component_id`。
- 主管／審查部視角：`load` 時看 `user["role"]`，在 ctx 記下；最後一步 `components` 改成覆核按鈕（`choice`），`submit` 呼叫既有覆核 API。
- mock 每段自動停 1.2 秒（`GUIDED_DELAY`，測試與真模型不停）。

## API（已掛好，不用改 main.py）

| 方法 | 路徑 | 回傳 |
|---|---|---|
| GET | `/api/<module>/guided/<subject_id>` | `GuidedState` JSON（第一次會建進度並跑第 1 步的 prepare） |
| POST | `/api/<module>/guided/<subject_id>/event` | `{event, value}` → NDJSON：`progress`*、`error`?、`state`、`done` |
| POST | `/api/<module>/guided/<subject_id>/chat` | `{text}` → NDJSON：`state`、`done` |

權限 = 角色可用模組（`auth.roles.modules_for`）。`event` 為 `restart` 時清掉這位行員這個案件的進度。錯誤（必填未完成、步驟沒開放）用 `error` 事件，狀態不變。

## 元件 data 格式（`frontend/src/guided/components.tsx`，白名單外的不畫）

| type | data | 送出的事件 |
|---|---|---|
| `form` | `{fields: [{key, label, value, options?, ai?}]}` | `field {component_id, field, value}` |
| `choice` | `{key?, label?, options: [..], value, multi?}` | `select {component_id, key, value}` |
| `lights` | `{items: [{label, light: green/yellow/red, text?}]}` | — |
| `cards` | `{value?, items: [{id, title, nums?: [[標籤, 值]], lines?, light?}]}` | `select {component_id, value: id}` |
| `slider` | `{key, label, min, max, step?, value, unit?, ref?}` | 放手時 `field {component_id, field: key, value}` |
| `calc_card` | `{items: [[標籤, 值, 註?]]}` | — |
| `checklist` | `{items: [{label, status: ok/missing/expired, note?}]}` | — |
| `qa` | `{items: [{key, question, choices?, answer?, tag?}]}` | `answer {component_id, key, value}` |
| `finding` | `{key, index, total, light?, title, quote?, suggestion?, actions?, decision?}` | 第一個動作 `accept`，其餘 `reject`；`{component_id, key, value: 動作文字}` |
| `doc_preview` | `{title?, editable?, sections: [{key, heading, body}]}` | 可改時 `field {component_id, field: key, value}` |

文字照文字撰寫規範：不用「你」「喔」「吧」「！」；畫面不放工具英文名、JSON、`mock`、`LLM`、`CLOUD_MODE`（鐵律 35）。

## 前端：`frontend/src/<module>/guided.tsx`

```tsx
import { GuidedPage, type GuidedConfig } from "../guided/GuidedPage";
export const config: GuidedConfig = {
  module: "wealth",
  layout: "chat",                 // 財管、授信、行銷 = chat；法遵、投研、客服 = doc
  defaultId: "W001",
  loadList: async () => [{ label: "待準備", items: [{ id: "W001", title: "王建民（虛構）", sub: "66 歲" }] }],  // 用既有 API 分組
  renderDoc: (state, refresh) => <DocView ... />,   // 只有 doc 版型要；用模組既有元件
  renderExtra: (state) => ({}),                     // 選用：某步多放的東西
  onSelect: (id) => window.location.replace(href("wealth", { customer: id })),
};
export default function WealthGuided({ subjectId }: { subjectId?: string }) {
  return <GuidedPage config={config} subjectId={subjectId} />;
}
```

接到路由（`App.tsx` 換掉舊頁、`?classic=1` 留舊畫面，F-285）由**主代理合併時做**；子代理只 export。不能 import `web/`。

## 測試：`backend/tests/test_guided_<module>.py`

- 參考 `backend/tests/test_guided_engine.py`。用 `client` fixture＋`login_as(client, "<角色帳號>")`（見 `tests/conftest.py`）打 API，或直接 `engine.handle(FLOW, id, user, event, value)`。
- 要涵蓋（模組部分）：T-HN-157 必填未完成不能下一步、回上一步保留值、stale、stopped；T-HN-158 `field/select/goto/back` 時閘道沒被呼叫、對話沒新訊息，`next` 只新增一則；T-HN-160 每則 Agent 訊息 ≤ 60 字、最多一個問號、選項 0 或 2～4 個；T-HN-161 mock 主線結果跟舊流程一致（變更文件第 10 節）。
- 測試名稱帶 ID，例 `test_t_hn_161_wealth_wang_submit`。`cd backend && .venv/bin/python -m pytest -q` 全過；前端 `npm run build` 要過。

## 已知待辦（主代理）

- `/api/reset` 還沒呼叫 `app.guided.engine.reset_all()`（S0 只能在 main.py 加 include_router）；重置後引導進度要靠「重新開始」。
