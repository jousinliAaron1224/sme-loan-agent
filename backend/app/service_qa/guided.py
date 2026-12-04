"""F-295 客服品質的引導式工作頁（變更文件 7.6，文件型）。包在既有品檢引擎外面，不複製邏輯：

- 批次品檢：每通一段，呼叫既有的批次 API 產生器（api_service_qa._batch，同一套 Agent 迴圈與程式評分）
- 逐通處理：每通一則 `finding`（送輔導／轉法遵／不處理），決定只記在 ctx
- 輔導卡確認：`doc_preview` 可改字；按下一步後才真的送出輔導（engine.send_coaching）與轉法遵（engine.escalate）
- 今日摘要：engine.summary 的平均分數、通過率、需回電清單

subject_id 固定是 "today"（今日這一批通話）。
"""
from __future__ import annotations

from typing import Any

from ..guided import labels
from ..guided.engine import BaseFlow, Task
from ..guided.texts import script as _script

mock_guided = _script()  # 固定文字劇本（不呼叫模型；經 app/guided/texts.py 取用）
from .store import get_store

SUBJECT = "today"

# 進度軸中文名稱（howto：labels.py 客服品質段落可補；子代理只改自己的檔，先在這裡補，主代理可搬進 labels.py）
for _k, _v in {"qa_call": ("逐通品檢", "評分、情緒分析與 AI 判讀"),
               "draft_coaching": ("輔導卡", "整理每位客服的輔導卡"),
               "send_coaching": ("送出輔導卡", "送出輔導卡給客服人員"),
               "escalate_to_compliance": ("轉法遵", "節錄逐字稿送法遵檢核")}.items():
    labels.TOOLS.setdefault(_k, _v)
ACT_COACH, ACT_ESCALATE, ACT_SKIP = "送輔導", "轉法遵", "不處理"


def _engine():
    from . import engine
    return engine


def _consume(it) -> None:
    for _ in it:
        pass


def _issue(c) -> dict:
    """這通最主要的一個問題：程式沒通過的規則優先（重大缺失、不當推銷在前），其次 AI 判讀的發現。"""
    failed = [r for r in c.rules if r.status == "fail"]
    failed.sort(key=lambda r: (not r.major, r.rule_id != "R-QA05", r.rule_id))
    if failed:
        r = failed[0]
        return {"title": f"{r.label}：{r.message}" if r.message else r.label, "quote": r.quote, "time": r.time,
                "rule_id": r.rule_id}
    if c.findings:
        f = c.findings[0]
        return {"title": f.message, "quote": f.quote, "time": f.time, "rule_id": f.rule_id or ""}
    if c.risk and c.risk.reasons:
        return {"title": "；".join(c.risk.reasons), "quote": "", "time": None, "rule_id": ""}
    return {"title": "需複核", "quote": "", "time": None, "rule_id": ""}


def _coach_text(c) -> str:
    if not c.coaching:
        return ""
    lines = []
    for i, it in enumerate(c.coaching.items, 1):
        line = f"{i}. {it.problem}"
        if it.suggestion:
            line += f" 建議：{it.suggestion}"
        lines.append(line)
    if c.coaching.note:
        lines.append(c.coaching.note)
    return "\n".join(lines)


class ServiceQaFlow(BaseFlow):
    module = "service_qa"
    final_label = "完成今日品檢"

    # ── 資料 ──
    def load(self, subject_id: str, user: dict) -> dict:
        if subject_id.lower() != SUBJECT:
            raise KeyError(subject_id)
        st = get_store()
        return {"user": user, "call_ids": st.call_ids(), "start": "", "decisions": {}, "edits": {},
                "sent": [], "escalated": [], "coaching_ok": "", "total": len(st.call_ids())}

    def title(self, ctx: dict) -> str:
        return f"今日通話品檢（{ctx['total']} 通）"

    def _calls(self, ctx: dict) -> list:
        st = get_store()
        return [st.call(cid) for cid in ctx["call_ids"]]

    def _scored(self, ctx: dict) -> bool:
        return all(c.status == "scored" for c in self._calls(ctx))

    def pending(self, ctx: dict) -> list:
        """有扣分、有 AI 發現或客訴風險高的通話；開始的那通排第一。"""
        rows = [c for c in self._calls(ctx) if c.status == "scored" and (
            (c.score or 0) < 100 or c.findings or (c.risk and c.risk.level == "high"))]
        if ctx.get("start"):
            rows.sort(key=lambda c: c.call_id != ctx["start"])
        return rows

    def _actions(self, c) -> list[str]:
        acts = [ACT_COACH]
        if _engine().escalation_seg_ids(c):
            acts.append(ACT_ESCALATE)
        return acts + [ACT_SKIP]

    def _to_coach(self, ctx: dict) -> list:
        return [c for c in self.pending(ctx) if ctx["decisions"].get(c.call_id) == ACT_COACH]

    # ── 每一步 ──
    def components(self, step: str, ctx: dict) -> list:
        calls = self._calls(ctx)
        if step == "batch":
            done = sum(1 for c in calls if c.status == "scored")
            return [{"type": "calc_card", "id": "batch", "data": {"items": [
                ["今日通話", f"{len(calls)} 通"], ["已品檢", f"{done} 通"],
                ["品檢內容", "逐通評分、情緒分析、AI 判讀"]]}}]
        if step == "pending":
            rows = self.pending(ctx)
            items = [{"id": c.call_id, "title": f"{c.call_id} {c.topic}",
                      "nums": [["分數", f"{c.score} 分"], ["風險", {"high": "高", "medium": "中", "low": "低"}.get(
                          c.risk.level if c.risk else "low", "低")]],
                      "lines": [c.agent_name, _issue(c)["title"]],
                      "light": "red" if (c.risk and c.risk.level == "high") or any(r.major for r in c.rules if r.status == "fail")
                      else "yellow"} for c in rows]
            normal = len(calls) - len(rows)
            comps: list[dict[str, Any]] = [{"type": "cards", "id": "pending", "data": {"value": ctx.get("start") or "",
                                                                                  "items": items}}]
            if normal:
                comps.append({"type": "lights", "id": "normal", "data": {"items": [
                    {"label": f"{normal} 通正常", "light": "green", "text": "沒有扣分，不需處理"}]}})
            return comps
        if step == "handle":
            rows = self.pending(ctx)
            dec = ctx["decisions"]
            cur = next((c for c in rows if c.call_id not in dec), rows[-1] if rows else None)
            if cur is None:
                return []
            iss = _issue(cur)
            sugg = cur.coaching.items[0].suggestion if (cur.coaching and cur.coaching.items) else ""
            return [{"type": "finding", "id": "handle", "data": {
                "key": cur.call_id, "index": rows.index(cur) + 1, "total": len(rows),
                "light": "red" if (cur.risk and cur.risk.level == "high") or iss["rule_id"] in ("R-QA02", "R-QA05")
                else "yellow",
                "title": f"{cur.call_id} {cur.agent_name}：{iss['title']}", "quote": iss["quote"],
                "suggestion": sugg, "actions": self._actions(cur), "decision": dec.get(cur.call_id),
                "time": iss["time"]}}]
        if step == "coaching":
            secs = [{"key": c.call_id, "heading": f"{c.agent_name}・{c.call_id} {c.topic}",
                     "body": ctx["edits"].get(c.call_id, _coach_text(c))} for c in self._to_coach(ctx)]
            return [{"type": "doc_preview", "id": "coaching",
                     "data": {"title": "輔導卡", "editable": True, "sections": secs}}]
        if step == "daily":
            s = _engine().summary(get_store())
            items = [["平均分數", f"{s['avg_score']} 分", f"{s['scored']} 通"]]
            items += [[p["label"], f"{p['passed']}／{p['total']}", "通過"] for p in s["pass_rates"]]
            top = "、".join(f"{x['label']} {x['count']} 通" for x in s["top_issues"]) or "沒有扣分"
            items.append(["常見問題", top])
            cb = "、".join(f"{x['call_id']} {x['agent_name']}" for x in s["callbacks"]) or "無"
            items.append(["需回電", cb])
            items.append(["輔導卡已送出", f"{len(ctx['sent'])} 張"])
            if ctx["escalated"]:
                items.append(["轉法遵", "、".join(ctx["escalated"])])
            return [{"type": "calc_card", "id": "daily", "data": {"items": items}}]
        return []

    def summary(self, step: str, ctx: dict) -> str:
        if step == "batch":
            s = _engine().summary(get_store())
            return f"{s['scored']} 通完成・平均 {s['avg_score']} 分" if s["scored"] else "尚未品檢"
        if step == "pending":
            return f"{len(self.pending(ctx))} 通待處理"
        if step == "handle":
            dec = ctx["decisions"]
            esc = sum(1 for v in dec.values() if v == ACT_ESCALATE)
            return f"{len(dec)} 通已處理・{esc} 件轉法遵" if esc else f"{len(dec)} 通已處理"
        if step == "coaching":
            n = len(ctx["sent"]) or len(self._to_coach(ctx))
            return f"{n} 張輔導卡已送出" if ctx["sent"] else f"{n} 張輔導卡待送出"
        if step == "daily":
            s = _engine().summary(get_store())
            return f"需回電 {len(s['callbacks'])} 位"
        return ""

    def can_next(self, step: str, ctx: dict) -> bool:
        if step == "pending":
            return self._scored(ctx)
        if step == "handle":
            return all(c.call_id in ctx["decisions"] for c in self.pending(ctx))
        return True

    def inputs(self, step: str, ctx: dict) -> Any:
        if step == "pending":
            return ctx.get("start", "")
        if step == "handle":
            return sorted(ctx["decisions"].items())
        if step == "coaching":
            return (sorted(ctx["decisions"].items()), sorted(ctx["edits"].items()))
        return None

    # ── AI 先跑 ──
    def prepare(self, step: str, ctx: dict):
        if step == "pending":
            from ..api_service_qa import _batch
            ids = ctx["call_ids"]
            for n, cid in enumerate(ids, 1):
                def run(cid=cid) -> str:
                    _consume(_batch([cid], ctx["user"]))
                    c = get_store().call(cid)
                    risk = {"high": "高", "medium": "中", "low": "低"}.get(c.risk.level if c.risk else "low", "低")
                    return f"{cid} {c.score} 分・風險{risk}"
                yield Task("qa_call", run, activity=f"第 {n}／{len(ids)} 通", eta_seconds=15,
                           basis=[{"code": "R-QA01～R-QA06", "title": "客服品質評分表"}] if n == 1 else [])
        elif step == "coaching":
            def drafts() -> str:
                return f"{len(self._to_coach(ctx))} 張輔導卡已備妥"
            yield Task("draft_coaching", drafts)
        elif step == "daily":
            yield from self._send_tasks(ctx)

    def _send_tasks(self, ctx: dict):
        eng = _engine()
        for c in self._to_coach(ctx):
            if c.call_id in ctx["sent"] or not c.coaching or c.coaching.status == "sent":
                continue

            def send(c=c) -> str:
                edited = ctx["edits"].get(c.call_id)
                if edited is not None and edited != _coach_text(c):
                    eng.update_coaching(c.call_id, None, edited, "客服主管")
                eng.send_coaching(c.call_id, ctx["user"])
                ctx["sent"].append(c.call_id)
                return f"{c.call_id} {c.agent_name}"
            yield Task("send_coaching", send)
        for cid, act in ctx["decisions"].items():
            if act != ACT_ESCALATE or cid in ctx["escalated"]:
                continue

            def esc(cid=cid) -> str:
                e = eng.escalate(cid, ctx["user"])
                ctx["escalated"].append(cid)
                return f"{cid} 已送法遵檢核（{e.case_id}）"
            yield Task("escalate_to_compliance", esc)

    # ── 對話 ──
    def say(self, step: str, ctx: dict):
        return mock_guided.say("service_qa", step, self._fmt(ctx))

    def recap(self, step: str, ctx: dict) -> str:
        return mock_guided.recap("service_qa", step, self._fmt(ctx))

    def answer(self, text: str, ctx: dict) -> str:
        return mock_guided.service_qa_answer(text, self._fmt(ctx))

    def _fmt(self, ctx: dict) -> dict:
        s = _engine().summary(get_store())
        rows = self.pending(ctx) if self._scored(ctx) else []
        return {"total": ctx["total"], "scored": s["scored"], "avg": s["avg_score"], "pending": len(rows),
                "normal": ctx["total"] - len(rows), "coach": len(self._to_coach(ctx)),
                "escalate": sum(1 for v in ctx["decisions"].values() if v == ACT_ESCALATE),
                "callbacks": len(s["callbacks"]), "sent": len(ctx["sent"]),
                "top": (s["top_issues"][0]["label"] if s["top_issues"] else "")}

    # ── 事件（不呼叫模型）──
    def on_event(self, event: str, value: dict, ctx: dict) -> None:
        cid = str(value.get("component_id", ""))
        if event == "select" and cid == "pending":
            ctx["start"] = str(value.get("value", ""))
        elif event in ("accept", "reject") and value.get("key"):
            act = str(value.get("value") or (ACT_COACH if event == "accept" else ACT_SKIP))
            ctx["decisions"][str(value["key"])] = act
        elif event == "field" and cid == "coaching":
            ctx["edits"][str(value.get("field", ""))] = str(value.get("value", ""))
        elif event == "select" and value.get("option"):
            if value.get("step") == "coaching" or "送出" in str(value["option"]):
                ctx["coaching_ok"] = str(value["option"])

    def submit(self, ctx: dict) -> str:
        s = _engine().summary(get_store())
        return (f"今日品檢完成：{s['scored']} 通，平均 {s['avg_score']} 分，"
                f"輔導卡 {len(ctx['sent'])} 張已送出，需回電 {len(s['callbacks'])} 位。")


FLOW = ServiceQaFlow()
