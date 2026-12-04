"""F-41 進度軸（共用）。每個節點底下有具名的背景 Agent；依開始時間推進，讀取時計算，不用執行緒、不呼叫模型。

節點：{stage, label, agents:[{name, activities}], seconds, status, started, done_at, kind, blocker}
kind：auto（背景 Agent，時間到就完成）／wait_user（等使用者動作）／bank（由銀行端介面決定）
"""
from __future__ import annotations

import time
from typing import Callable

TODO, RUNNING, DONE, BLOCKED = "todo", "running", "done", "blocked"


def start(nodes: list[dict], at: float | None = None) -> None:
    nodes[0].update(status=RUNNING, started=at or time.time())


def tick(nodes: list[dict], blocker: Callable[[dict], dict | None], ready: Callable[[dict], bool], bank: Callable[[dict, float], bool],
         now: float | None = None) -> list[dict]:
    """推進；回這次剛完成的節點。blocker 回 {text, action} 表示卡住。"""
    now = now or time.time()
    finished = []
    i = 0
    while i < len(nodes):
        n = nodes[i]
        if n["status"] == DONE:
            i += 1
            continue
        if n["status"] == TODO:
            break
        el = now - n["started"]
        b = blocker(n)
        # 卡住：跑到一半停下來，解掉後從一半繼續
        if b and el >= n["seconds"] * .5:
            n.update(status=BLOCKED, blocker=b)
            break
        if n["status"] == BLOCKED:
            n.update(status=RUNNING, blocker=None, started=now - n["seconds"] * .5)
            el = n["seconds"] * .5
        ok = el >= n["seconds"] if n["kind"] == "auto" else ready(n) if n["kind"] == "wait_user" else bank(n, el)
        if not ok:
            break
        end = n["started"] + n["seconds"] if n["kind"] != "wait_user" else now
        n.update(status=DONE, done_at=min(end, now))
        finished.append(n)
        if i + 1 < len(nodes):
            nodes[i + 1].update(status=RUNNING, started=n["done_at"])
        i += 1
    return finished


def _eta(s: float) -> str:
    return "預計 1 分鐘內" if s < 60 else f"預計 {round(s / 60)} 分鐘"


def view(nodes: list[dict], clock: Callable[[float], str], now: float | None = None) -> list[dict]:
    now = now or time.time()
    out = []
    for n in nodes:
        el = (now - n["started"]) if n.get("started") else 0
        frac = 1.0 if n["status"] == DONE else .5 if n["status"] == BLOCKED else min(.97, el / n["seconds"]) if n["status"] == RUNNING and n["seconds"] else 0.0
        agents = []
        for a in n["agents"]:
            acts = a["activities"]
            k = min(len(acts) - 1, int(frac * len(acts)))
            agents.append({"name": a["name"], "activity": acts[k], "progress": round(frac, 2)})
        cur = agents[min(len(agents) - 1, int(frac * len(agents)))] if agents else {"name": "", "activity": "", "progress": 0}
        out.append({"stage": n["stage"], "label": n["label"], "status": n["status"], "agent": cur["name"], "activity": cur["activity"], "agents": agents,
                    "progress": round(frac, 2), "eta": n.get("eta") or _eta(max(0, n["seconds"] - el)), "eta_seconds": round(max(0, n["seconds"] - el), 1),
                    "blocker": n.get("blocker"), "done_at": clock(n["done_at"]) if n.get("done_at") else "", "kind": n["kind"]})
    return out
