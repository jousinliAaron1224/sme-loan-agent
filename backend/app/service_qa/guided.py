"""F-295 客服品質的引導式工作頁（變更文件 7.6，文件型）。包在既有品檢引擎外面，不複製邏輯：

- 批次品檢：每通一段，呼叫既有的批次 API 產生器（api_service_qa._batch，同一套 Agent 迴圈與程式評分）
- 逐通處理：每通一則 `finding`（送輔導／轉法遵／不處理），決定只記在 ctx
- 輔導卡確認：`doc_preview` 可改字；按下一步後才真的送出輔導（engine.send_coaching）與轉法遵（engine.escalate）
- 今日摘要：engine.summary 的平均分數、通過率、需回電清單

subject_id 固定是 "today"（今日這一批通話）。

UIUX 第五份（F-356 原 F-325、F-326～F-329；F-348／F-350）：
- 待處理通話（F-326）：卡片平常一行（通話編號＋名稱、客服姓名）；點開的那一張（ctx["open"]）才帶分數、風險、問題＋時間點；
  同時只展開一張、再點收起；不放燈號、長說明、規則代碼。「正常 N 通」不加說明。
- 逐通處理（F-327）：標題＝通話名稱＋客服姓名＋問題名稱（時間點）；不放原文框（中間逐字稿照舊捲到並標色）與燈號；
  「全部採用建議」（bulk／accept_all）＝把還沒處理的都設成「送輔導」（依建議處理）。
- 今日摘要（F-328）：每格只有標題＋數字；不放「通過」「N 通」小字與「常見問題」。
- F-350：中間步驟「下一步」一律可按；沒處理的通話由 todo() 帶到最後一步彙總（不擋，客服品質沒有送出關卡）。
"""
from __future__ import annotations

from typing import Any

from ..guided import labels
from ..guided.engine import BaseFlow, Task
from ..guided.texts import script as _script

mock_guided = _script()  # 固定文字劇本（不呼叫模型；經 app/guided/texts.py 取用）
from .store import get_store
from .types import CATEGORY_LABEL, mmss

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


def _problem(c) -> str:
    """問題名稱＋時間點：「不當推銷（02:18）」。程式沒通過的規則用規則中文名；AI 判讀的發現用第一句。"""
    failed = [r for r in c.rules if r.status == "fail"]
    failed.sort(key=lambda r: (not r.major, r.rule_id != "R-QA05", r.rule_id))
    if failed:
        name, t = failed[0].label, failed[0].time
    elif c.findings:
        f = c.findings[0]
        name, t = CATEGORY_LABEL.get(f.category, f.category), f.time
    elif c.risk and c.risk.reasons:
        name, t = c.risk.reasons[0], None
    else:
        name, t = "需複核", None
    return f"{name}（{mmss(t)}）" if t is not None else name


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
                "sent": [], "escalated": [], "coaching_ok": "", "total": len(st.call_ids()), "open": ""}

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
                ["今日通話", f"{len(calls)} 通"], ["已品檢", f"{done} 通"]]}}]   # 第五份：不放「品檢內容」說明格
        if step == "pending":
            rows = self.pending(ctx)
            order = {cid: i for i, cid in enumerate(ctx["call_ids"])}
            opened = ctx.get("open", "")
            items = []
            for c in sorted(rows, key=lambda x: order.get(x.call_id, 0)):   # 卡片照通話順序，點了不跳位
                it: dict[str, Any] = {"id": c.call_id, "title": f"{c.call_id} {c.topic}　{c.agent_name}　"
                                      + ("▾" if c.call_id == opened else "▸")}
                if c.call_id == opened:
                    risk = {"high": "高", "medium": "中", "low": "低"}.get(c.risk.level if c.risk else "low", "低")
                    it["lines"] = [f"分數 {c.score} 分　風險 {risk}", _problem(c)]
                items.append(it)
            normal = len(calls) - len(rows)
            comps: list[dict[str, Any]] = [{"type": "cards", "id": "pending", "data": {"value": opened, "items": items}}]
            if normal:
                comps.append({"type": "lights", "id": "normal", "data": {"items": [
                    {"label": f"{normal} 通", "light": "green"}]}})
            return comps
        if step == "handle":
            rows = self.pending(ctx)
            dec = ctx["decisions"]
            cur = next((c for c in rows if c.call_id not in dec), rows[-1] if rows else None)
            if cur is None:
                return []
            iss = _issue(cur)
            sugg = cur.coaching.items[0].suggestion if (cur.coaching and cur.coaching.items) else ""
            # F-327：不放燈號、原文框（quote）、規則代碼與 AI 判讀字樣；標題不重複
            return [{"type": "finding", "id": "handle", "data": {
                "key": cur.call_id, "index": rows.index(cur) + 1, "total": len(rows),
                "title": f"{cur.call_id} {cur.topic}　{cur.agent_name}　{_problem(cur)}",
                "suggestion": sugg, "actions": self._actions(cur), "decision": dec.get(cur.call_id),
                "time": iss["time"]}}]
        if step == "coaching":
            secs = [{"key": c.call_id, "heading": f"{c.agent_name}・{c.call_id} {c.topic}",
                     "body": ctx["edits"].get(c.call_id, _coach_text(c))} for c in self._to_coach(ctx)]
            return [{"type": "doc_preview", "id": "coaching",
                     "data": {"title": "輔導卡", "editable": True, "sections": secs}}]
        if step == "daily":
            s = _engine().summary(get_store())
            # F-328：每格只有標題＋數字（不放「通過」「N 通」小字、不放「常見問題」）
            items = [["平均分數", f"{s['avg_score']} 分"]]
            items += [[p["label"], f"{p['passed']}／{p['total']}"] for p in s["pass_rates"]]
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
        """F-350：中間步驟一律可按；沒處理的通話由 todo() 帶到最後一步（不擋）。"""
        return True

    # ── F-350 ──
    def todo(self, ctx: dict) -> list[dict]:
        if not self._scored(ctx):
            return []
        return [{"text": f"{c.call_id} {c.topic}　{c.agent_name}", "step": "handle"}
                for c in self.pending(ctx) if c.call_id not in ctx["decisions"]]

    def bulk(self, step: str, ctx: dict) -> bool:
        return step == "handle" and any(c.call_id not in ctx["decisions"] for c in self.pending(ctx))

    def accept_all(self, step: str, ctx: dict) -> None:
        """全部採用建議＝還沒處理的通話都「送輔導」（依建議處理）；已個別決定的不動。"""
        if step != "handle":
            return
        for c in self.pending(ctx):
            ctx["decisions"].setdefault(c.call_id, ACT_COACH)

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
                           basis=[{"title": "客服品質評分表"}] if n == 1 else [])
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
            v = str(value.get("value", ""))
            ctx["open"] = "" if ctx.get("open") == v else v   # F-326：同時只展開一張；再點收起
            if v:
                ctx["start"] = v                                # 逐通處理從點過的那一通開始（沿用）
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
