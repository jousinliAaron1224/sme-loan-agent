"""F-292 行銷企劃的引導式工作頁（變更文件 7.3）：包在既有流程 D（marketing_workbench＋工具 handler）外面，不複製邏輯。

subject_id＝活動編號（MK-001）。AI 先跑的每一段直接呼叫既有工具的 handler（同 Agent 迴圈會呼叫的那些），
文字與條件取自 mock 劇本（mock_marketing），所以 mock 主線結果跟舊流程一致（T-HN-161）。
核准企劃、派發名單只有行銷主管／管理員（鐵律 17，工具 handler 本身也檢查）。
"""
from __future__ import annotations

from types import SimpleNamespace

from ..auth.roles import MARKETING_APPROVE_ROLES
from ..bank.store import BankError
from ..display_text import display_name, display_text
from ..guided import labels
from ..guided.engine import BaseFlow, GuidedError, Task
from ..guided.texts import script as _script

mock_guided = _script()  # 固定文字劇本（不呼叫模型；經 app/guided/texts.py 取用）
from ..tools import marketing_workbench as mw

# 進度軸中文（labels.TOOLS 沒有的才補；共用檔由主代理合併時可搬進 labels.py 行銷段落）
for _k, _v in {
    "suggest_opportunities": ("商機掃描", "掃描客戶資料找出商機"),
    "get_campaign": ("讀目標與商品", "讀取活動目標與商品"),
    "build_segment": ("建客群", "依條件計算客群人數"),
    "screen_audience": ("篩名單", "依規則逐層排除"),
    "estimate_campaign": ("預估成效", "依歷史回應率試算"),
    "write_plan_section": ("寫企劃書", "撰寫企劃書段落"),
    "draft_copy": ("寫文案與法遵預檢", "各通路文案寫入並預檢"),
    "submit_copy_to_compliance": ("送法遵檢核", "法遵審查中"),
    "submit_plan_for_approval": ("送主管核准", "主管核准中"),
    "dispatch_leads": ("派發名單", "派發給理專"),
}.items():
    labels.TOOLS.setdefault(_k, _v)

STEP_BASIS = {
    "audience": [{"code": "R-MK01", "title": "行銷名單篩選規則", "doc_id": "KB-POL-06"}],
    "copy": [{"code": "R-CP01", "title": "宣傳資料不得保本或保證獲利", "doc_id": "KB-POL-06"}],
}


def _tool(name: str):
    import importlib
    return importlib.import_module(f"..tools.{name}", __package__).TOOL


def _run(ctx: dict, name: str, args: dict | None = None) -> dict:
    """直接呼叫既有工具 handler（ToolContext.customer_id 放活動編號，同 Agent 迴圈）。"""
    from ..tools.registry import ToolContext
    tc = ToolContext(store=None, customer_id=ctx["campaign_id"], session=SimpleNamespace(actor=ctx["user"]))  # type: ignore[arg-type]
    return _tool(name).handler(args or {}, tc)


def _conclusion(camp) -> str:
    """F-345／F-346：法遵狀態只寫結論（不寫案號 CP-005、不寫示範模式）。"""
    c = camp.compliance or {}
    if not c.get("case_id") or (c.get("status") or "none") == "none":
        return "未送"
    return mw.CONCLUSION_LABEL.get(c.get("status"), "審查中")


def _summ(name: str, r: dict) -> str:
    try:
        return _tool(name).summarize(r)
    except Exception:
        return ""


class MarketingFlow(BaseFlow):
    module = "marketing"
    final_label = "派發"

    # ── 資料 ──
    def load(self, subject_id: str, user: dict) -> dict:
        try:
            camp = mw.campaign(subject_id)
        except BankError:
            raise KeyError(subject_id) from None
        return {"campaign_id": camp.campaign_id, "user": dict(user or {}), "role": (user or {}).get("role", ""),
                "op_id": camp.opportunity_id or "", "opps": [], "copy_choice": "", "audience_ok": "",
                "name": camp.title}

    def _camp(self, ctx: dict):
        return mw.campaign(ctx["campaign_id"])

    def on_restart(self, subject_id: str) -> None:
        """「重新開始」：活動已送審或已派發時，行銷資料回到初始，才能從頭再走一次（等同重置 Demo 的行銷部分）。"""
        try:
            camp = mw.campaign(subject_id)
        except Exception:
            return
        if (camp.dispatch or {}).get("task_count") or camp.compliance or camp.approval:
            mw.reset()

    def title(self, ctx: dict) -> str:
        return f"{ctx['campaign_id']} {display_name(self._camp(ctx).title)}"

    def _op(self, ctx: dict) -> dict:
        return next((o for o in ctx["opps"] if o.get("op_id") == ctx["op_id"]), {})

    # ── 每一步 ──
    def components(self, step: str, ctx: dict) -> list:
        camp = self._camp(ctx)
        if step == "opportunity":
            return [{"type": "cards", "id": "opps", "data": {"value": ctx["op_id"], "items": [
                {"id": o["op_id"], "title": display_name(o["title"]), "nums": [["", f"{o['count']} 人"]],
                 "lines": [display_text(o.get("reason", ""))]}
                for o in ctx["opps"]]}}]
        if step == "goal":
            prod = mw.products_of(camp)
            from .types import PURPOSE_LABEL
            return [{"type": "form", "id": "goal", "data": {"fields": [
                {"key": "product", "label": "商品", "value": "、".join(f"{p.get('product_id')} {display_name(p.get('name'))}" for p in prod) or "（無）", "ai": True},
                {"key": "purpose", "label": "目的", "value": PURPOSE_LABEL.get(camp.purpose, camp.purpose),
                 "options": list(PURPOSE_LABEL.values()), "ai": True},
                {"key": "budget", "label": "預算（元）", "value": str(camp.budget), "ai": True},
                {"key": "period_start", "label": "開始日", "value": camp.period_start, "ai": True},
                {"key": "period_end", "label": "結束日", "value": camp.period_end, "ai": True},
            ]}}]
        if step == "audience":
            f, est = camp.funnel, camp.estimate
            if f is None:
                return []
            items = [["符合條件", f"{f.matched} 人"], ["最終名單", f"{f.final} 人"]]
            if est is not None:
                items += [["預估回應", f"{est.responses} 人（{est.response_rate * 100:.1f}%）"],
                          ["預估轉換", f"{est.conversions} 人（{est.conversion_rate * 100:.1f}%）"]]  # F-347：不放「預估，參考用」
            checks = [{"label": f"{s.label}", "status": "missing" if s.removed else "ok",
                       "note": f"排除 {s.removed} 人" if s.removed else "無"} for s in f.steps if s.rule_id]
            return [{"type": "calc_card", "id": "funnel", "data": {"items": items}},
                    {"type": "checklist", "id": "excluded", "data": {"items": checks}}]
        if step == "copy":
            # F-345：卡片平常一行（通路＋字數＋預檢結果），點開才看全文與「選為主打」；版本號只留在資料（version）
            self._choice(ctx)
            items = []
            for ch in camp.channels:
                c = camp.copies.get(ch)
                if c is None:
                    continue
                items.append({"id": ch, "title": mw.CHANNEL_LABEL[ch], "version": c.version, "fold": True,
                              "badge": "主打" if ctx["copy_choice"] == ch else "",
                              "lines": [display_text(c.text)], "disabled": not c.passed, "passed": c.passed,
                              "nums": [["", f"{len(c.text)} 字"], ["", "法遵預檢通過" if c.passed else "法遵預檢未通過"]]})
            plan = [{"key": p.section_id, "heading": p.title, "body": display_text(p.text)} for p in camp.plan if p.text]
            out = [{"type": "cards", "id": "copies", "data": {"value": ctx["copy_choice"], "select_label": "選為主打",
                                                              "items": items}}]
            if plan:
                out.append({"type": "doc_preview", "id": "plan", "data": {"title": "企劃書", "sections": plan}})
            return out
        if step == "approval":
            # F-346：每列只有狀態詞＋項目名稱；「要處理」的列點開才看修訂說明＋「前往修改」
            comp, appr = camp.compliance or {}, camp.approval or {}
            lights = [{"label": "法遵檢核", "light": "green" if comp.get("status") in ("approve", "conditional") else "yellow",
                       "conclusion": _conclusion(camp)}]
            for r in comp.get("revisions") or []:
                lights.append({"label": f"法遵修訂：{mw.CHANNEL_LABEL.get(r.get('channel'), '')}", "light": "yellow",
                               "detail": display_text(str(r.get("note") or "已換成修訂稿").removeprefix("法遵修訂：")),
                               "action": {"label": "前往修改", "event": "goto", "value": {"step": "copy"}}})
            ok = appr.get("status") == "approved"
            lights.append({"label": "主管核准", "light": "green" if ok else "yellow",
                           **({} if ok else {"detail": "待行銷主管核准"})})
            return [{"type": "lights", "id": "review", "data": {"items": lights}}]
        if step == "dispatch":
            f = camp.funnel
            return [{"type": "calc_card", "id": "confirm", "data": {"items": [
                ["名單", f"{f.final if f else 0} 人"],
                ["通路", "、".join(mw.CHANNEL_LABEL[c] for c in camp.channels)],
                ["期間", f"{camp.period_start}～{camp.period_end}"],
                ["發送", "系統不發送訊息，由理專聯繫"]]}}]
        return []

    def summary(self, step: str, ctx: dict) -> str:
        camp = self._camp(ctx)
        if step == "opportunity":
            op = self._op(ctx)
            return f"{op.get('title', '自行新增')}・{op.get('count', 0)} 人" if op else "自行新增活動"
        if step == "goal":
            return f"{'、'.join(camp.product_ids) or '無商品'}・{camp.budget / 10000:g} 萬・{camp.period_start[5:]}～{camp.period_end[5:]}"
        if step == "audience":
            f, est = camp.funnel, camp.estimate
            rate = f"・預估轉換 {est.conversion_rate * 100:.0f}%" if est else ""
            return f"{f.final if f else 0} 人{rate}"
        if step == "copy":
            n = sum(1 for c in camp.copies.values() if c.passed)
            return f"主打{mw.CHANNEL_LABEL.get(ctx['copy_choice'], '')}・{n} 通路預檢通過"
        if step == "approval":
            ok = (camp.approval or {}).get("status") == "approved"
            return f"法遵{_conclusion(camp)}・" + ("主管核准" if ok else "待主管核准")
        if step == "dispatch":
            d = camp.dispatch or {}
            return f"已派發 {d.get('task_count', 0)} 人" if d.get("task_count") else "待派發"
        return ""

    def can_next(self, step: str, ctx: dict) -> bool:
        camp = self._camp(ctx)
        if step == "opportunity":
            return bool(ctx["op_id"])
        if step == "goal":
            return bool(camp.period_start and camp.period_end) and camp.budget >= 0
        if step == "audience":
            return camp.funnel is not None and camp.funnel.final > 0
        if step == "copy":
            # 第五份 4.3：只擋「預檢未通過的文案當主打」；主打預設第一個預檢通過的通路
            ch = self._choice(ctx)
            return bool(ch) and camp.copies[ch].passed and mw.copies_ready(camp)
        if step == "approval":
            return True  # F-350：中間步驟不擋；法遵與主管核准改成派發時的關卡（blockers）
        if step == "dispatch":
            return not (camp.dispatch or {}).get("task_count")
        return True

    def _choice(self, ctx: dict) -> str:
        """主打通路：行員選的；還沒選 → 第一個預檢通過的通路（「下一步」等於採用）。"""
        camp = self._camp(ctx)
        if not ctx["copy_choice"] or ctx["copy_choice"] not in camp.copies:
            ctx["copy_choice"] = next((ch for ch in camp.channels if ch in camp.copies and camp.copies[ch].passed), "")
        return ctx["copy_choice"]

    def blockers(self, ctx: dict) -> list[dict]:
        """派發前的關卡（鐵律 17：核准與派發照舊要法遵結論＋行銷主管核准）。"""
        camp = self._camp(ctx)
        out = []
        if (camp.compliance or {}).get("status") not in ("approve", "conditional"):
            out.append({"text": "法遵檢核尚未同意", "step": "approval"})
        if (camp.approval or {}).get("status") != "approved":
            out.append({"text": "企劃尚待行銷主管核准", "step": "approval"})
        return out

    def stop(self, step: str, ctx: dict):
        camp = self._camp(ctx)
        if step == "approval" and (camp.compliance or {}).get("status") == "reject":
            return ("法遵檢核不同意，需修改文案後重送", [])
        if step == "dispatch" and ctx["role"] not in MARKETING_APPROVE_ROLES:
            return ("派發名單需要行銷主管角色", [])
        return None

    def inputs(self, step: str, ctx: dict):
        camp = self._camp(ctx)
        if step == "opportunity":
            return ctx["op_id"]
        if step == "goal":
            return (ctx["op_id"], camp.budget, camp.period_start, camp.period_end, camp.purpose, tuple(camp.product_ids))
        if step == "audience":
            return (ctx["op_id"], camp.budget, tuple(camp.product_ids))
        if step == "copy":
            return ctx["copy_choice"]
        return None

    # ── AI 先跑 ──
    def prepare(self, step: str, ctx: dict):
        cid = ctx["campaign_id"]
        if step == "opportunity":
            def scan() -> str:
                ctx["opps"] = mw.opportunities()
                return f"找到 {len(ctx['opps'])} 個商機"
            yield Task("suggest_opportunities", scan)
        elif step == "goal":
            def read() -> str:
                camp = self._camp(ctx)
                op = self._op(ctx)
                if op and not camp.product_ids and op.get("product_ids"):
                    camp.product_ids = list(op["product_ids"])
                return f"{camp.title}；商品 {'、'.join(camp.product_ids) or '無'}"
            yield Task("get_campaign", read)
        elif step == "audience":
            from ..guided.texts import marketing_script
            DEFAULT_CONDITIONS = marketing_script().DEFAULT_CONDITIONS

            def seg() -> str:
                camp = self._camp(ctx)
                op = self._op(ctx)
                conds = camp.segment.public()['conditions'] or (DEFAULT_CONDITIONS if op.get("op_id") in ("", camp.opportunity_id)
                                                    else op.get("conditions")) or DEFAULT_CONDITIONS
                conds = [{k: c[k] for k in ("field", "op", "value")} for c in conds]
                return _summ("build_segment", _run(ctx, "build_segment", {"conditions": conds}))
            yield Task("build_segment", seg, basis=STEP_BASIS["audience"])
            yield Task("screen_audience", lambda: _summ("screen_audience", _run(ctx, "screen_audience")))
            yield Task("estimate_campaign", lambda: _summ("estimate_campaign", _run(ctx, "estimate_campaign")))
        elif step == "copy":
            yield Task("write_plan_section", lambda: self._write_plan(ctx))
            yield Task("draft_copy", lambda: self._draft_copies(ctx), basis=STEP_BASIS["copy"])
        elif step == "approval":
            def comp() -> str:
                camp = self._camp(ctx)
                if (camp.compliance or {}).get("case_id"):
                    return mw.compliance_text(camp)
                return _summ("submit_copy_to_compliance", _run(ctx, "submit_copy_to_compliance"))
            yield Task("submit_copy_to_compliance", comp, activity="法遵審查中")

            def approve() -> str:
                camp = self._camp(ctx)
                if (camp.approval or {}).get("status") == "approved":
                    return f"{camp.approval.get('by', '')} 已核准"
                if ctx["role"] not in MARKETING_APPROVE_ROLES:
                    return "已通知行銷主管，待核准"
                return _summ("submit_plan_for_approval", _run(ctx, "submit_plan_for_approval"))
            yield Task("submit_plan_for_approval", approve, activity="主管核准中")
        _ = cid

    def _write_plan(self, ctx: dict) -> str:
        from ..guided.texts import marketing_script
        PLAN_ORDER = marketing_script().PLAN_ORDER
        camp = self._camp(ctx)
        f, seg = camp.funnel, camp.segment
        texts = {
            "background": (f"本活動鎖定定存即將到期、現金部位偏高的客戶，目的為{camp.public().get('purpose_label', '轉配置')}。"
                           f"依客群條件符合 {seg.count} 位，經程式合規篩選後最終名單 {f.final if f else 0} 位。"
                           "活動以邀約理專面談、檢視資產配置為主，不強調收益。"),
            "audience": (f"目標客群條件：{'、'.join(c.get('label', '') for c in seg.public()['conditions'] if c.get('label'))}，"
                         f"符合 {seg.count} 位。名單由程式依條件產生，AI 只提出條件，不挑選個別客戶。"),
            "schedule": (f"活動期間 {camp.period_start} 至 {camp.period_end}。行銷主管核准且法遵核決後派發名單，"
                         f"理專依名單聯繫，派發後 {mw.policy().get('contact_due_days', 14)} 天內完成第一次聯繫並標記結果。"),
            "risks": ("1. 配息不代表報酬，基金配息來源可能為本金，對外說明不得暗示保本。\n"
                      "2. 高齡客戶僅限理專面談，並加強說明商品風險與流動性。\n"
                      "3. 系統不發送任何簡訊、LINE、Email；文案經法遵核決後才能派發。"),
        }
        for sid in PLAN_ORDER:
            if not any(p.section_id == sid and p.text for p in camp.plan):
                mw.save_section(camp, sid, texts[sid], "ai")
        return f"企劃書 {len(PLAN_ORDER)} 段草稿完成"

    def _draft_copies(self, ctx: dict) -> str:
        """同 mock 劇本：第一版 → 預檢退回就依原因改寫（每個通路最多 3 版）。已有通過的版本不重寫。"""
        from ..guided.texts import marketing_script
        _mk = marketing_script()
        MAX_COPY_TRIES, MarketingScript, _fix = _mk.MAX_COPY_TRIES, _mk.MarketingScript, _mk._fix
        camp = self._camp(ctx)
        if (camp.compliance or {}).get("case_id"):
            return "文案已送法遵，沿用現有版本"
        prods = mw.products_of(camp)
        blocked = 0
        for ch in camp.channels:
            if ch in camp.copies and camp.copies[ch].passed:
                continue
            text = MarketingScript.first_draft(ch, prods[0] if prods else {})
            for _ in range(MAX_COPY_TRIES):
                r = _run(ctx, "draft_copy", {"channel": ch, "text": text})
                if r["status"] == "saved":
                    break
                blocked += 1
                text = _fix(ch, text, r.get("blocks") or [])
        ok = sum(1 for c in camp.copies.values() if c.passed)
        return f"{ok} 個通路預檢通過；預檢擋下 {blocked} 次並已改寫"

    # ── 對話 ──
    def say(self, step: str, ctx: dict):
        return mock_guided.say("marketing", step, self._chat_ctx(ctx))

    def recap(self, step: str, ctx: dict) -> str:
        return mock_guided.recap("marketing", step, self._chat_ctx(ctx))

    def answer(self, text: str, ctx: dict) -> str:
        return mock_guided.marketing_answer(text, self._chat_ctx(ctx))

    def _chat_ctx(self, ctx: dict) -> dict:
        camp = self._camp(ctx)
        f, est = camp.funnel, camp.estimate
        return {"final": f.final if f else 0, "matched": f.matched if f else 0,
                "conv": f"{est.conversion_rate * 100:.0f}%" if est else "", "budget": f"{camp.budget / 10000:g} 萬",
                "op": display_name(self._op(ctx).get("title", "")), "channel": mw.CHANNEL_LABEL.get(self._choice(ctx), ""),
                "compliance": _conclusion(camp), "n_opps": len(ctx["opps"])}

    # ── 事件（不呼叫模型）──
    def on_event(self, event: str, value: dict, ctx: dict) -> None:
        camp = self._camp(ctx)
        if event == "select":
            cid, v = value.get("component_id"), value.get("value")
            if cid == "opps" and v:
                ctx["op_id"] = str(v)
            elif cid == "copies" and v in camp.channels:
                c = camp.copies.get(str(v))
                if c is None or not c.passed:
                    raise GuidedError("法遵預檢未通過的文案不能當主打")
                ctx["copy_choice"] = str(v)
            elif value.get("option") == "自行新增活動":
                ctx["op_id"] = ctx["op_id"] or (camp.opportunity_id or "")
            elif value.get("option") in ("確認", "放寬條件"):  # 「確認」按鈕已拿掉（F-344），舊事件照收
                ctx["audience_ok"] = value["option"]
            return
        if event == "field" and value.get("component_id") == "goal":
            key, v = value.get("field"), str(value.get("value", "")).strip()
            if camp.status in ("dispatched", "closed"):
                raise GuidedError("名單已派發，活動已鎖定")
            if key == "budget":
                try:
                    n = int(float(v.replace(",", "")))
                except ValueError:
                    raise GuidedError("預算要是數字") from None
                if n < 0:
                    raise GuidedError("預算不能是負數")
                camp.budget = n
                if camp.segment.conditions:
                    mw.call(mw.ms().recompute, camp.campaign_id)
            elif key in ("period_start", "period_end"):
                setattr(camp, key, v)
            elif key == "purpose":
                from .types import PURPOSE_LABEL
                code = next((k for k, lab in PURPOSE_LABEL.items() if lab == v or k == v), None)
                if code:
                    camp.purpose = code

    def submit(self, ctx: dict) -> str:
        if ctx["role"] not in MARKETING_APPROVE_ROLES:
            raise GuidedError("派發名單需要行銷主管角色")
        r = _run(ctx, "dispatch_leads")
        return f"已派發 {r['task_count']} 位客戶給理專；系統沒有發送任何簡訊、LINE、Email。"


FLOW = MarketingFlow()
