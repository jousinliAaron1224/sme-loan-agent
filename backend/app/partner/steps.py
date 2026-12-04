"""F-42 工作頁步驟清單（共用）。每個模組只提供自己的步驟內容，狀態規則、回上一步、下一步都在這裡。

模組的 flow 物件 m 要有：
- IDS（步驟 id，由上而下）、TITLE（id → 名稱）、SPECS（id → 面板 spec）、FINAL（最後一步的 id，按鈕是送出而不是下一步）
- validate(spec)、hydrate(component, facts)
- inputs(step)：這一步的結果取決於哪些值；和確認當時不同就要重新確認
- can_next(step)、summary(step, facts)、next_error(step)
- before_next(step) -> bool：確認前的檢查（回 False 表示這次不前進）
- recap(step, to) -> str：按「下一步」後的一則總結；say(text, step)
- ACTOR：稽核日誌的操作者
"""
from __future__ import annotations

from . import state


def drafting() -> bool:
    """送出前：畫面是步驟清單；送出後：畫面是進度軸。"""
    s = state.get()
    return bool(s["module"]) and s["stage"] != "submitted"


def status(m, step: str) -> str:
    """done／stale（需重新確認）／todo。"""
    signed = state.get()["signed"]
    if step not in signed:
        return "todo"
    return "done" if signed[step] == m.inputs(step) else "stale"


def frontier(m) -> str:
    return next((k for k in m.IDS if status(m, k) != "done"), m.IDS[-1])


def reachable(m, step: str) -> bool:
    return step in m.IDS and (status(m, step) == "done" or step == frontier(m))


def sign(m, step: str) -> None:
    state.get()["signed"][step] = m.inputs(step)


def goto(m, step: str) -> None:
    if not drafting() or not reachable(m, step):
        raise state.ActionError("此步驟尚未開放")
    state.get()["at"] = step


def next_step(m) -> None:
    """確認目前步驟，對話新增一則總結並帶出下一步。"""
    s = state.get()
    if not drafting():
        raise state.ActionError("申請已送出")
    step = s["at"]
    if step == m.FINAL:
        raise state.ActionError("請確認後送出")
    if not m.can_next(step):
        raise state.ActionError(m.next_error(step))
    if not m.before_next(step):
        return
    sign(m, step)
    state.audit(m.ACTOR, f"完成步驟：{m.TITLE[step]}")
    s["at"] = frontier(m)
    m.say(m.recap(step, s["at"]), step)


def back(m) -> None:
    s = state.get()
    i = m.IDS.index(s["at"]) if drafting() else 0
    if i == 0:
        raise state.ActionError("目前為第一步")
    s["at"] = m.IDS[i - 1]
    state.audit(m.ACTOR, f"回上一步：{m.TITLE[s['at']]}")


def view(m, f) -> list[dict]:
    if not drafting():
        return []
    s, fr = state.get(), frontier(m)
    if not reachable(m, s["at"]):  # 前面的步驟變了，先回到要重新確認的那一步
        s["at"] = fr
    out = []
    for i, k in enumerate(m.IDS):
        st = status(m, k)
        look = "current" if k == s["at"] else st if st != "todo" else "ready" if k == fr else "locked"
        item = {"panel_id": k, "no": i + 1, "title": m.TITLE[k], "status": look, "open": k == s["at"], "can_open": reachable(m, k),
                "summary": m.summary(k, f) if st != "todo" and k != s["at"] else "", "can_back": i > 0, "can_next": False, "components": []}
        if k == s["at"]:
            item["can_next"] = m.can_next(k)
            item["components"] = [{**c, "data": m.hydrate(c, f)} for c in m.validate(m.SPECS[k])["components"]]
        out.append(item)
    return out
