"""流程（workflow）註冊表（F-19）。

每個流程定義自己的：系統提示詞、可用工具清單、範例問題。mock 劇本也依流程分開（mock provider 看工具清單判斷）。
- `retail_demo`（流程 R）：個人銀行示範——查帳、支出分析、轉帳（既有功能，預設流程）。
- `wealth_proposal`（流程 B）：財管建議書 Agent——理專選客戶，Agent 健檢、試算、配置、合規檢查、寫建議書、送覆核。
- `credit_memo`（流程 A，F-50）：授信報告 Agent——RM 選授信案件，Agent 徵信分析、交叉驗證、合規檢查、AI 審查員提問、RM 回覆後送審。

建立 session 不帶 workflow_id 時用 DEFAULT_WORKFLOW，所以既有行為與測試不變（T-HN-016）。
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Callable

if TYPE_CHECKING:
    from ..agent.session import Session
    from ..bank.store import BankStore


@dataclass(frozen=True)
class Workflow:
    workflow_id: str
    name: str
    description: str
    user_role: str                      # customer（客戶自己用）／advisor（理專用）／rm（企金 RM 用）
    tools: tuple[str, ...]
    system_prompt: Callable[["BankStore", "Session"], str]
    samples: tuple[str, ...] = ()
    max_steps: int = 0                  # 一輪最多幾次模型呼叫；0＝用 Agent 迴圈的預設（8）

    def public(self) -> dict:
        return {"workflow_id": self.workflow_id, "name": self.name, "description": self.description,
                "user_role": self.user_role, "tools": list(self.tools), "samples": list(self.samples)}


DEFAULT_WORKFLOW = "retail_demo"


def _registry() -> dict[str, Workflow]:
    from .retail_demo import WORKFLOW as retail
    from .wealth_proposal import WORKFLOW as wealth
    from .credit_memo import WORKFLOW as credit
    from .compliance_review import WORKFLOW as compliance_review   # 流程 C1（README 第 15 節）
    from .reg_change import WORKFLOW as reg_change                 # 流程 C2
    from .service_qa import WORKFLOW as service_qa                 # 流程 F（README 第 18 節）
    from .research_report import WORKFLOW as research               # 流程 E（README 第 17 節）
    from .marketing_campaign import WORKFLOW as marketing           # 流程 D（README 第 16 節）
    from .kb_assistant import WORKFLOW as kb_assistant             # 知識庫助理（README 21.4）
    return {w.workflow_id: w for w in (retail, wealth, credit, compliance_review, reg_change, service_qa, research, marketing, kb_assistant)}


WORKFLOWS = _registry()


def get_workflow(workflow_id: str | None) -> Workflow:
    """找不到就丟 KeyError（API 層轉成 404）。"""
    return WORKFLOWS[workflow_id or DEFAULT_WORKFLOW]
