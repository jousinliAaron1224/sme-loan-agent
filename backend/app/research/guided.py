"""F-294 投研報告的引導式工作頁（變更文件 7.5，文件型）。包在既有投研引擎外面，不複製邏輯：

- 本月重點：research.moves.detect_moves（顯著變動，純程式）
- 觀點：研究員逐類選（AI 不預選）；起草後用 research_workbench.apply_house_view 寫入，證據沿用起草時的證據
- 起草：既有「AI 起草」Agent 劇本（loop.run_turn + DRAFT_MESSAGE），再跑規則檢查
- 審稿意見：request_research_review.review；接受／略過只記在 ctx，下一步才寫回（同 /review/{q}/answer）
- 客戶版與法遵：make_client_version.make_client（送流程 C）
- 送主管發布：既有 publish_report 劇本，停在確認卡，由研究主管確認（/publish/decision）
"""
from __future__ import annotations

from typing import Any, Iterator

from ..guided import labels
from ..guided.engine import BaseFlow, Task
from ..guided.texts import script as _script

mock_guided = _script()  # 固定文字劇本（不呼叫模型；經 app/guided/texts.py 取用）

VIEW_OPTIONS = ["加碼", "中立", "減碼"]
ACT_ACCEPT, ACT_SKIP = "接受", "略過"

# 進度軸中文名稱（howto：labels.py 投研段落可補；子代理只改自己的檔，先在這裡補，主代理可搬進 labels.py）
for _k, _v in {"detect_moves": ("顯著變動", "讀市場資料、找超過 2σ 的變動"),
               "draft_report": ("AI 起草", "依資料與觀點撰寫各段"),
               "apply_house_view": ("寫入觀點", "寫入研究員選的觀點並做規則檢查"),
               "request_research_review": ("AI 審稿", "模擬審稿員提出意見"),
               "answer_review": ("審稿回覆", "記錄研究員的處理"),
               "make_client_version": ("客戶版與法遵", "產生客戶版、送法遵檢核")}.items():
    labels.TOOLS.setdefault(_k, _v)


def _rw():
    from ..tools import research_workbench as rw
    return rw


def _types():
    from ..research import types
    return types


def _session(r, user):
    from ..main import sessions
    s = sessions.get(r.session_id) if r.session_id else None
    if s is None:
        s = sessions.create(r.report_id, "research_report")
        r.session_id = s.session_id
    s.actor = user
    return s


def _run_agent(r, user, message: str) -> list[dict]:
    """跑既有 Agent 劇本（同 api_research._agent_stream）：發布確認卡記進 publish_request。"""
    from ..agent import loop
    from ..main import store
    rw = _rw()
    s = _session(r, user)
    events = []
    with s.lock:
        for e in loop.run_turn(store, s, message):
            if e.get("type") == "confirmation_required" and e.get("tool") == "publish_report":
                rw.extra(r)["publish_request"] = {"action_id": e["action_id"], "session_id": s.session_id,
                                                  "card": e["card"], "requested_by": (user or {}).get("name", ""),
                                                  "requested_at": rw.now_text()}
                rw.refresh_status(r)
            events.append(e)
    return events


class ResearchFlow(BaseFlow):
    module = "research"
    final_label = "送研究主管發布"

    # ── 資料 ──
    def load(self, subject_id: str, user: dict) -> dict:
        from ..bank.store import BankError
        try:
            r = _rw().get_report(subject_id, create=True)
        except BankError as exc:
            raise KeyError(subject_id) from exc
        if r is None:
            raise KeyError(subject_id)
        return {"report_id": r.report_id, "user": user, "moves": [], "highlights": [], "views": {}, "reasons": {},
                "review": {}, "requested": False}

    def report(self, ctx: dict):
        return _rw().get_report(ctx["report_id"], create=True)

    def title(self, ctx: dict) -> str:
        r = self.report(ctx)
        return f"{r.report_id} {r.title}"

    def _assets(self, ctx: dict) -> list[tuple[str, str, str]]:
        """(代碼, 名稱, 上月觀點)"""
        t = _types()
        r = self.report(ctx)
        hv = r.house_view
        out = []
        for code in t.ASSET_CLASSES:
            it = hv.item(code) if hv else None
            out.append((code, t.ASSET_LABEL[code], t.VIEW_LABEL.get(it.prev_view, "") if it else ""))
        return out

    def _open_questions(self, ctx: dict) -> list:
        return list(self.report(ctx).review_questions)

    # ── 每一步 ──
    def components(self, step: str, ctx: dict) -> list:
        r = self.report(ctx)
        if step == "highlights":
            return [{"type": "choice", "id": "highlights", "data": {
                "key": "highlights", "label": "本月顯著變動（超過 2σ）與重要事件，可多選",
                "options": [m["label"] for m in ctx["moves"]], "value": ctx["highlights"], "multi": True}}]
        if step == "views":
            comps: list[dict[str, Any]] = []
            for code, name, prev in self._assets(ctx):
                comps.append({"type": "choice", "id": f"view-{code}", "data": {
                    "key": code, "label": f"{name}（上月{prev or '無'}）", "options": VIEW_OPTIONS,
                    "value": ctx["views"].get(code, "")}})
            comps.append({"type": "form", "id": "reasons", "data": {"fields": [
                {"key": code, "label": f"{name}理由（可空白）", "value": ctx["reasons"].get(code, "")}
                for code, name, _ in self._assets(ctx)]}})
            return comps
        if step == "draft":
            chk = r.last_check or {}
            fails = [x for x in chk.get("results", []) if x.get("status") == "fail"]
            items = [{"label": f"{x.get('rule_id', '')} {x.get('title') or x.get('label') or ''}".strip(),
                      "light": "red" if x.get("severity") == "BLOCK" else "yellow", "text": x.get("message", "")}
                     for x in fails]
            if not items:
                items = [{"label": "規則檢查", "light": "green", "text": "沒有 BLOCK"}]
            done = sum(1 for s in r.sections if (s.fact_text or s.view_text))
            return [{"type": "calc_card", "id": "draft", "data": {"items": [
                        ["已完成段落", f"{done}／{len(r.sections)} 段"], ["規則檢查", f"第 {r.check_rounds} 輪"]]}},
                    {"type": "lights", "id": "checks", "data": {"items": items}}]
        if step == "review":
            qs = self._open_questions(ctx)
            if not qs:
                return [{"type": "lights", "id": "review", "data": {"items": [
                    {"label": "審稿意見", "light": "green", "text": "沒有審稿意見"}]}}]
            cur = next((q for q in qs if q.q_id not in ctx["review"]), qs[-1])
            sev = {"high": "red", "medium": "yellow", "low": "green"}.get(cur.severity, "yellow")
            sec = r.section(cur.section_id)
            return [{"type": "finding", "id": "review", "data": {
                "key": cur.q_id, "index": qs.index(cur) + 1, "total": len(qs), "light": sev,
                "title": cur.question, "quote": (sec.title if sec else ""),
                "suggestion": "接受：依意見補充理由；略過：維持原內容", "actions": [ACT_ACCEPT, ACT_SKIP],
                "decision": ctx["review"].get(cur.q_id), "section_id": cur.section_id}}]
        if step == "client":
            c = r.compliance
            light = "green" if (c.status == "signed" and c.conclusion != "reject") else (
                "red" if c.conclusion == "reject" else "yellow")
            text = {"signed": f"法遵已核決（{c.conclusion}）", "submitted": f"已送法遵 {c.case_id}，待核決",
                    "not_submitted": "尚未送法遵"}.get(c.status, c.status)
            cc = (r.last_check or {})
            return [{"type": "lights", "id": "compliance", "data": {"items": [
                        {"label": "客戶版法遵", "light": light, "text": text}]}},
                    {"type": "calc_card", "id": "client", "data": {"items": [
                        ["客戶版段落", f"{len(r.client_sections)} 段"],
                        ["客戶版規則檢查", f"BLOCK {cc.get('block_count', 0)} 項"]]}}]
        if step == "publish":
            rw = _rw()
            probs = rw.publish_problems(r)
            items = [["報告", f"{r.report_id} {r.title}"], ["資料基準日", r.as_of],
                     ["狀態", _types().STATUS_LABEL.get(r.status, r.status)]]
            items += [["待處理", p] for p in probs]
            return [{"type": "calc_card", "id": "publish", "data": {"items": items}}]
        return []

    def summary(self, step: str, ctx: dict) -> str:
        r = self.report(ctx)
        if step == "highlights":
            names = [h.split("（")[0].split(" ")[0] for h in ctx["highlights"]]
            return "、".join(names[:3]) + (f" 等 {len(names)} 則" if len(names) > 3 else "")
        if step == "views":
            return "・".join(f"{name}{ctx['views'].get(code, '')}" for code, name, _ in self._assets(ctx)[:3]) + "…"
        if step == "draft":
            return f"{sum(1 for s in r.sections if (s.fact_text or s.view_text))} 段完成"
        if step == "review":
            return f"{len(ctx['review'])} 則已處理"
        if step == "client":
            c = r.compliance
            return "客戶版法遵通過" if c.status == "signed" and c.conclusion != "reject" else "客戶版待法遵核決"
        if step == "publish":
            return "待主管發布" if ctx["requested"] else ""
        return ""

    def can_next(self, step: str, ctx: dict) -> bool:
        if step == "highlights":
            return bool(ctx["highlights"])
        if step == "views":
            return all(ctx["views"].get(code) for code, _, _ in self._assets(ctx))
        if step == "draft":
            lc = self.report(ctx).last_check
            return bool(lc) and not lc.get("block_count")
        if step == "review":
            return all(q.q_id in ctx["review"] for q in self._open_questions(ctx))
        return True

    def stop(self, step: str, ctx: dict):
        if step != "publish" or ctx["requested"]:
            return None
        probs = _rw().publish_problems(self.report(ctx))
        if not probs:
            return None
        return (probs[0], [{"label": "重新查詢法遵結果", "event": "select", "value": {"component_id": "sync"}}])

    def inputs(self, step: str, ctx: dict) -> Any:
        if step == "highlights":
            return list(ctx["highlights"])
        if step == "views":
            return (sorted(ctx["views"].items()), sorted(ctx["reasons"].items()))
        if step == "review":
            return sorted(ctx["review"].items())
        return None

    # ── AI 先跑 ──
    def prepare(self, step: str, ctx: dict) -> Iterator[Task]:
        if step == "highlights":
            def moves() -> str:
                from ..research.moves import detect_moves
                r = self.report(ctx)
                res = detect_moves(r.as_of, _rw().rstore())
                ctx["moves"] = [{"id": m["move_id"], "label": m["label"]} for m in res["moves"]]
                return f"{len(ctx['moves'])} 則顯著變動"
            yield Task("detect_moves", moves, basis=[{"code": "2σ", "title": "顯著變動門檻（近 60 個月）"}])
        elif step == "draft":
            def draft() -> str:
                from ..api_research import DRAFT_MESSAGE
                r = self.report(ctx)
                _run_agent(r, ctx["user"], DRAFT_MESSAGE.format(report_id=r.report_id, as_of=r.as_of))
                return f"{sum(1 for s in r.sections if (s.fact_text or s.view_text))} 段完成"
            yield Task("draft_report", draft, eta_seconds=30)
            yield Task("apply_house_view", lambda: self._apply_views(ctx))
        elif step == "review":
            def review() -> str:
                from ..tools.request_research_review import review as run_review
                res = run_review(self.report(ctx))
                return f"{len(res['questions'])} 則意見（high {res['high_count']} 則）"
            yield Task("request_research_review", review)
        elif step == "client":
            yield Task("answer_review", lambda: self._answer_review(ctx))

            def client() -> str:
                from ..tools.make_client_version import make_client, summarize
                return summarize(make_client(self.report(ctx), ctx["user"]))
            yield Task("make_client_version", client)

    def _apply_views(self, ctx: dict) -> str:
        rw, t = _rw(), _types()
        r = self.report(ctx)
        code_of = {v: k for k, v in t.VIEW_LABEL.items()}
        hl_ids = [m["id"] for m in ctx["moves"] if m["label"] in ctx["highlights"]]
        views = []
        for code, _, _ in self._assets(ctx):
            it = r.house_view.item(code)
            view = code_of.get(ctx["views"].get(code, ""), it.view)
            reason = ctx["reasons"].get(code) or it.reason
            ev = list(it.evidence)
            if view != it.prev_view and len(ev) < 2:
                ev += [x for x in hl_ids if x not in ev]
            views.append({"asset_class": code, "view": view, "reason": reason, "evidence": ev})
        changed = sum(1 for v in views if r.house_view.item(v["asset_class"]).view != v["view"])
        rw.apply_house_view(r, views, "human")
        res = rw.run_check(r, "advisor")
        tail = "規則檢查通過" if not res.get("block_count") else f"BLOCK {res.get('block_count')} 項"
        return f"{changed} 類依研究員判斷調整，{tail}"

    def _answer_review(self, ctx: dict) -> str:
        from ..wealth import audit
        from ..auth.deps import actor_of
        r = self.report(ctx)
        name, uid = actor_of(ctx["user"], r.author or "研究員")
        n = 0
        for q in r.review_questions:
            act = ctx["review"].get(q.q_id)
            if not act or q.status == "resolved":
                continue
            q.reply = "接受意見，已補充理由與資料依據。" if act == ACT_ACCEPT else "研究員評估後維持原內容。"
            q.status = "resolved"
            audit.append(name, "answer_review", r.report_id, {"q_id": q.q_id, "severity": q.severity}, actor_id=uid)
            n += 1
        _rw().refresh_status(r)
        return f"{n} 則已回覆"

    # ── 對話 ──
    def _fmt(self, ctx: dict) -> dict:
        r = self.report(ctx)
        return {"moves": len(ctx["moves"]), "picked": len(ctx["highlights"]),
                "sections": sum(1 for s in r.sections if (s.fact_text or s.view_text)),
                "questions": len(r.review_questions), "handled": len(ctx["review"]),
                "case_id": r.compliance.case_id or "", "report_id": r.report_id}

    def say(self, step: str, ctx: dict):
        return mock_guided.say("research", step, self._fmt(ctx))

    def recap(self, step: str, ctx: dict) -> str:
        return mock_guided.recap("research", step, self._fmt(ctx))

    def answer(self, text: str, ctx: dict) -> str:
        return mock_guided.research_answer(text, self._fmt(ctx))

    # ── 事件（不呼叫模型）──
    def on_event(self, event: str, value: dict, ctx: dict) -> None:
        cid = str(value.get("component_id", ""))
        if event == "select" and cid == "highlights":
            v = value.get("value")
            ctx["highlights"] = [str(x) for x in (v if isinstance(v, list) else [v] if v else [])]
        elif event == "select" and cid.startswith("view-"):
            ctx["views"][cid[5:]] = str(value.get("value", ""))
        elif event == "field" and cid == "reasons":
            ctx["reasons"][str(value.get("field", ""))] = str(value.get("value", ""))
        elif event in ("accept", "reject") and cid == "review" and value.get("key"):
            ctx["review"][str(value["key"])] = str(value.get("value") or (ACT_ACCEPT if event == "accept" else ACT_SKIP))

    def submit(self, ctx: dict) -> str:
        from ..api_research import PUBLISH_MESSAGE
        r = self.report(ctx)
        _run_agent(r, ctx["user"], PUBLISH_MESSAGE.format(report_id=r.report_id))
        if _rw().publish_pending(r):
            ctx["requested"] = True
            return f"{r.report_id} 已送研究主管發布，待主管確認。"
        return "發布條件尚未齊備，請依待處理項目補齊後再送。"


FLOW = ResearchFlow()
