"""T-HN-005 工具註冊：每個工具都有名稱、說明、參數 schema、是否需要確認。"""
import pytest

from app.tools.registry import Tool, load_tools, validate_tool


def test_T_HN_005_every_tool_is_complete():
    tools = load_tools()
    assert {"get_account_balance", "get_recent_transactions", "calculate_spending_stats"} <= set(tools)
    for name, tool in tools.items():
        assert validate_tool(tool) == [], f"{name} 欄位不完整"
        assert tool.name == name


@pytest.mark.parametrize("broken, missing", [
    (dict(name=""), "name"),
    (dict(description=" "), "description"),
    (dict(input_schema={}), "input_schema"),
    (dict(requires_confirmation=None), "requires_confirmation"),
    (dict(requires_confirmation=True), "describe_action"),
])
def test_T_HN_005_validation_catches_missing_fields(broken, missing):
    base = dict(name="x", description="d", input_schema={"type": "object", "properties": {}},
                requires_confirmation=False, handler=lambda a, c: {})
    base.update(broken)
    assert missing in validate_tool(Tool(**base))
