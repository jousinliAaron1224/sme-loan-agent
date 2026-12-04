"""工具註冊表（F-03）。

新增工具：在 backend/app/tools/ 新增一個 .py 檔，裡面定義 `TOOL = Tool(...)`，registry 會自動掃描載入。
會動到錢或送出申請的工具一定要 `requires_confirmation=True`（架構鐵律 3），Agent 迴圈會先跳確認卡。
"""
from __future__ import annotations

import importlib
import pkgutil
from dataclasses import dataclass
from functools import lru_cache
from typing import Any, Callable

from ..bank.store import BankStore
from ..llm.types import ToolSpec


@dataclass
class ToolContext:
    store: BankStore
    customer_id: str
    # 目前的 session（流程 B 的工具要讀寫建議書）；單獨呼叫工具時可以是 None
    session: Any = None


@dataclass
class Tool:
    name: str
    description: str
    input_schema: dict[str, Any]
    requires_confirmation: bool
    handler: Callable[[dict[str, Any], ToolContext], dict[str, Any]]
    # 步驟面板上顯示的一行結果摘要；沒給就用通用摘要
    summarize: Callable[[dict[str, Any]], str] | None = None
    # 需要確認的工具：產生確認卡內容；不合法（餘額不足等）時丟 BankError，就不跳卡、直接回錯誤給 Agent
    describe_action: Callable[[dict[str, Any], ToolContext], dict[str, Any]] | None = None
    # 回給模型的文字；沒給就把結果轉成 JSON（例如 search_bank_docs 要包成 <documents>）
    render_for_model: Callable[[dict[str, Any]], str] | None = None

    def spec(self) -> ToolSpec:
        return ToolSpec(name=self.name, description=self.description, input_schema=self.input_schema)


REQUIRED_FIELDS = ("name", "description", "input_schema", "requires_confirmation", "handler")


def validate_tool(tool: Tool) -> list[str]:
    """回傳缺少或不合法的欄位（T-HN-005）。"""
    problems = []
    if not isinstance(tool.name, str) or not tool.name:
        problems.append("name")
    if not isinstance(tool.description, str) or not tool.description.strip():
        problems.append("description")
    if not isinstance(tool.input_schema, dict) or tool.input_schema.get("type") != "object":
        problems.append("input_schema")
    if not isinstance(tool.requires_confirmation, bool):
        problems.append("requires_confirmation")
    if not callable(tool.handler):
        problems.append("handler")
    if tool.requires_confirmation and not callable(tool.describe_action):
        problems.append("describe_action")
    return problems


@lru_cache(maxsize=1)
def load_tools() -> dict[str, Tool]:
    from .. import tools as package

    found: dict[str, Tool] = {}
    for info in sorted(pkgutil.iter_modules(package.__path__), key=lambda m: m.name):
        if info.name == "registry":
            continue
        module = importlib.import_module(f"{package.__name__}.{info.name}")
        tool = getattr(module, "TOOL", None)
        if tool is None:
            continue
        problems = validate_tool(tool)
        if problems:
            raise ValueError(f"工具 {info.name} 欄位不完整：{problems}")
        if tool.name in found:
            raise ValueError(f"工具名稱重複：{tool.name}")
        found[tool.name] = tool
    return found


def tool_specs(names: tuple[str, ...] | list[str] | None = None) -> list[ToolSpec]:
    """給模型看的工具清單；names 是流程允許的工具（F-19），None = 全部。"""
    tools = load_tools()
    if names is None:
        return [t.spec() for t in tools.values()]
    return [tools[n].spec() for n in names if n in tools]
