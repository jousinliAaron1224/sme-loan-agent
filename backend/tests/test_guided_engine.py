"""後台引導式工作頁共用引擎（F-284）：T-HN-157、T-HN-158 的引擎部分，用一個假模組（不碰任何既有模組）。
各模組的 T-HN-157～161 由模組子代理在自己的測試檔補。一律離線。
"""
import pytest

from app.guided import engine, labels
from app.guided.engine import BaseFlow, Task

STEPS = labels.step_ids("compliance")  # 借法遵的 5 個步驟 id 當假模組的步驟


class FakeFlow(BaseFlow):
    module = "compliance"

    def __init__(self):
        self.model_calls = 0

    def load(self, subject_id, user):
        if subject_id == "NONE":
            raise KeyError(subject_id)
        return {"type": "", "stop": subject_id == "STOP"}

    def components(self, step, ctx):
        return [{"type": "form", "id": "f", "data": {"type": ctx["type"]}}] if step == STEPS[0] else []

    def can_next(self, step, ctx):
        return bool(ctx["type"]) if step == STEPS[0] else True

    def stop(self, step, ctx):
        return ("文件無法辨識", [{"label": "重新上傳", "event": "accept", "value": {}}]) if ctx["stop"] and step == STEPS[0] else None

    def inputs(self, step, ctx):
        return ctx["type"]  # 每一步都取決於文件類型 → 改了它，後面全部要重新確認

    def summary(self, step, ctx):
        return f"{ctx['type']}・{step}"

    def prepare(self, step, ctx):
        def run():
            self.model_calls += 1
            return "完成"
        yield Task("search_bank_docs", run)

    def say(self, step, ctx):
        return f"請確認{labels.step_title(self.module, step)}。", ["確認", "調整"]

    def recap(self, step, ctx):
        return "已確認。"

    def on_event(self, event, value, ctx):
        if event == "field":
            ctx["type"] = value.get("value", "")


USER = {"user_id": "u-test", "role": "admin"}


@pytest.fixture()
def flow():
    engine.reset_all()
    yield FakeFlow()
    engine.reset_all()


def send(flow, event, value=None, sid="CP-X"):
    events = list(engine.handle(flow, sid, USER, event, value))
    assert events[-1] == {"type": "done"}
    state = events[-2]["state"]
    errors = [e["message"] for e in events if e["type"] == "error"]
    return state, errors, events


def status(state):
    return [s["status"] for s in state["steps"]]


def test_t_hn_157_state_machine(flow):
    s = engine.open_session(flow, "CP-X", USER).to_state()
    assert status(s) == ["current", "locked", "locked", "locked", "locked"]
    assert s["steps"][0]["can_next"] is False
    _, err, _ = send(flow, "next")
    assert err  # 必填未完成不能前進
    send(flow, "field", {"component_id": "f", "value": "基金 DM"})
    s, err, _ = send(flow, "next")
    assert not err and s["at"] == STEPS[1]
    assert status(s)[:2] == ["done", "current"]
    s, _, _ = send(flow, "next")
    # 回上一步保留已填的值
    s, _, _ = send(flow, "back")
    assert s["at"] == STEPS[1]
    s, _, _ = send(flow, "goto", {"step": STEPS[0]})
    assert s["steps"][0]["components"][0]["data"]["type"] == "基金 DM"
    # 改了已完成的步驟 → 依賴它的步驟變 stale
    s, _, _ = send(flow, "field", {"component_id": "f", "value": "海報"})
    assert status(s)[1] == "stale"
    # 鎖住的步驟不能跳
    _, err, _ = send(flow, "goto", {"step": STEPS[4]})
    assert err


def test_t_hn_157_stopped(flow):
    s = engine.open_session(flow, "STOP", USER).to_state()
    assert s["steps"][0]["status"] == "stopped" and s["steps"][0]["stop_reason"]
    assert s["steps"][0]["can_next"] is False
    _, err, _ = send(flow, "next", sid="STOP")
    assert err


def test_t_hn_158_field_does_not_call_model(flow):
    s0 = engine.open_session(flow, "CP-X", USER).to_state()
    calls, chat = flow.model_calls, len(s0["chat"])
    for ev, val in (("field", {"value": "基金 DM"}), ("goto", {"step": STEPS[0]}), ("select", {"option": "確認"})):
        s, _, _ = send(flow, ev, val)
    assert flow.model_calls == calls and len(s["chat"]) == chat
    s, _, events = send(flow, "next")
    assert flow.model_calls == calls + 1  # 只有 next 跑 AI
    assert len(s["chat"]) == chat + 1  # 只新增一則 Agent 訊息
    assert any(e["type"] == "progress" for e in events)
    assert s["steps"][1]["ai_did"] == ["查詢內規：完成"]
    # 英文工具名不進狀態（鐵律 34）
    assert "search_bank_docs" not in str(s)


def test_submit_and_restart(flow):
    send(flow, "field", {"value": "基金 DM"})
    for _ in STEPS[:-1]:
        send(flow, "next")
    s, err, _ = send(flow, "submit")
    assert not err and s["stage"] == "submitted" and set(status(s)) == {"done"}
    _, err, _ = send(flow, "next")
    assert err
    s, _, _ = send(flow, "restart")
    assert s["stage"] == "drafting" and s["at"] == STEPS[0]


def test_api_unknown_module_flow(client):
    """還沒有 guided.py 的模組 → 404；不存在的模組 → 404。"""
    assert client.get("/api/nosuch/guided/X").status_code == 404
