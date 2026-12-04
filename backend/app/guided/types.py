"""F-284 引導式工作頁的狀態格式（README 23.4／變更文件 8.1）。前端 frontend/src/guided/types.ts 是同一份，改一邊要改另一邊。

GuidedState
 ├─ module          "wealth" | "credit" | "marketing" | "compliance" | "research" | "service_qa"
 ├─ subject_id      客戶或案件編號
 ├─ steps[]         {id, no, title, status, open, can_open, summary, stop_reason?, stop_actions[], components[], ai_did[], basis[], can_back, can_next, final, final_label}
 ├─ progress[]      {stage, label, status, activity, eta_seconds, done_at}（AI 在跑時才有）
 ├─ chat[]          {id, who: agent|staff, text, options[], step_id}
 ├─ focus?          {step_id, component_id, field}
 └─ confirm?        確認卡（沿用既有 ConfirmCard 格式：title、lines…）

鐵律 34：ai_did 只放中文句子；工具英文名、參數、JSON 不進這份狀態。
"""
from __future__ import annotations

from typing import Any, Literal, TypedDict

ModuleId = Literal["wealth", "credit", "marketing", "compliance", "research", "service_qa"]
MODULES: tuple[str, ...] = ("wealth", "credit", "marketing", "compliance", "research", "service_qa")

StepStatus = Literal["current", "done", "stale", "locked", "stopped"]
ProgressStatus = Literal["todo", "running", "done"]
EventName = Literal["next", "back", "goto", "field", "select", "answer", "accept", "reject", "submit", "restart", "accept_all"]
EVENTS: tuple[str, ...] = ("next", "back", "goto", "field", "select", "answer", "accept", "reject", "submit", "restart",
                           "accept_all")  # accept_all：F-350「全部採用建議」

# 第 6.5 節白名單：前端只畫這些；後端回傳別的類型前端不畫、記 log
COMPONENT_TYPES: tuple[str, ...] = (
    "form", "choice", "lights", "cards", "slider", "calc_card", "checklist", "qa", "finding", "doc_preview",
)


class Component(TypedDict, total=False):
    type: str            # COMPONENT_TYPES 之一
    id: str              # 步驟內唯一；field／select／answer 事件用它指元件
    data: Any            # 各元件自己的資料（見 docs/guided-module-howto.md）


class Basis(TypedDict, total=False):
    code: str            # 規則代碼或文件代碼（R-W02、D01、KB-POL-03-04）
    title: str           # 中文名稱
    doc_id: str          # 知識庫文件 ID（點了開右側知識庫）
    highlight: str       # 要標亮的段落 ID


class StopAction(TypedDict):
    label: str           # 按鈕文字（例「通知客戶重做 KYC」）
    event: str           # 按下送出的事件（通常 accept／reject／select）
    value: dict


class Step(TypedDict, total=False):
    id: str
    no: int
    title: str
    status: StepStatus
    open: bool           # 目前展開的那一步
    can_open: bool       # 收合時可以點開（已完成、或下一個要做的步驟）
    summary: str         # 完成時收合的一行（≤ 30 字，工程預設）
    stop_reason: str | None
    stop_actions: list[StopAction]
    components: list[Component]
    ai_did: list[str]    # 「AI 做了什麼」：中文結果句
    basis: list[Basis]   # 「依據」
    can_back: bool
    can_next: bool
    final: bool          # 最後一步：按鈕是送出
    final_label: str     # 例「送主管覆核」
    bulk: bool           # F-350：這一步上方顯示「全部採用建議」（送 accept_all）
    todo: list[dict]     # F-350：只在最後一步：[{text, step, block}]，block=True 的會擋送出，其他只提醒


class ProgressNode(TypedDict, total=False):
    stage: str
    label: str           # 中文名稱（labels.tool_label）
    status: ProgressStatus
    activity: str        # 一行「正在做什麼」
    eta_seconds: int | None
    done_at: str         # HH:MM


class ChatMsg(TypedDict, total=False):
    id: int
    who: Literal["agent", "staff"]
    text: str
    options: list[str]   # 2～4 個選項按鈕（選了 → 送 select 事件，value={"option": 文字}）
    step_id: str


class Focus(TypedDict, total=False):
    step_id: str
    component_id: str
    field: str


class GuidedState(TypedDict, total=False):
    module: str
    subject_id: str
    title: str           # 例「王建民（虛構）」
    at: str              # 目前展開的步驟 id
    stage: Literal["drafting", "submitted"]
    steps: list[Step]
    progress: list[ProgressNode]
    chat: list[ChatMsg]
    focus: Focus | None
    confirm: dict | None
