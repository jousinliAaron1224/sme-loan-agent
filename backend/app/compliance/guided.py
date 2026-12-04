"""F-293 法遵檢核的引導式工作頁（變更文件 7.4，文件型）：包在既有流程 C1 外面，不複製邏輯。

subject_id＝審查案件編號（CP-001）。「AI 初審」直接跑既有 Agent 迴圈（同 POST /reviews/{id}/run，mock 劇本），
處理發現事項、產生修訂稿、送主管核決分別沿用 api_compliance 的同一組函式（opinion.apply_revisions、
_compliance_common.rerun_checks／update_suggested），所以 mock 主線結果跟舊流程一致（T-HN-161）。
簽署意見書只有法遵主管（鐵律 20）：這裡的「送出」只把案件送到待核決，確認卡仍由主管在既有流程按。
"""
from __future__ import annotations

import re

from ..display_text import display_name, display_text
from ..guided import labels
from ..guided.engine import BaseFlow, GuidedError, Task
from ..guided.texts import script as _script

mock_guided = _script()  # 固定文字劇本（不呼叫模型；經 app/guided/texts.py 取用）
from .types import CONCLUSION_LABEL, CONCLUSIONS

for _k, _v in {
    "get_review_case": ("讀取文件", "讀取送審文件"),
    "classify_document": ("辨識類型", "辨識文件類型與商品"),
    "ai_review": ("AI 初審", "逐條比對廣告規則並判讀語意"),
    "check_product_facts": ("必要警語與商品核對", "核對警語與商品資料"),
    "revise_document": ("產生修訂稿", "套用處理結果並重跑檢查"),
    "compose_opinion": ("撰寫意見書", "整理結論與處理情形"),
}.items():
    labels.TOOLS.setdefault(_k, _v)

OFFICER = "法遵專員"
DOC_TYPE_LABEL = {"fund": "基金", "credit_card": "信用卡", "deposit": "存款", "fx": "外幣", "insurance": "保險",
                  "brand": "一般形象", "other": "其他"}
# 對話選項 → (文件類型, 用途)
OPTION_TYPE = {"基金 DM": ("fund", "DM"), "社群貼文": ("other", "社群"), "海報": ("other", "海報"), "話術稿": ("fund", "話術稿")}
SEV_ORDER = {"BLOCK": 0, "WARN": 1, "INFO": 2}
LIGHT = {"BLOCK": "red", "WARN": "yellow", "INFO": "green"}
ACCEPT = "接受建議改法"
REJECTS = ("不採用：屬事實陳述", "不採用：已另行說明")
DECISION_TEXT = {"accept": "接受建議改法", "edit": "自行改寫"}

# F-351：R-CP08 訊息「文件寫「台幣」，貨架 WP-004 是「美元」（計價幣別不一致）」→ 一句中文、不出現規則代碼與「貨架」
_CP08 = re.compile(r"文件寫「(?P<doc>.+?)」，貨架\s*(?P<pid>\S+)\s*是「(?P<shelf>.+?)」（(?P<what>.+?)不一致）")


def finding_title(f) -> str:
    """問題標題：規則中文名稱＋程式比對的內容（第五份 4.8）。畫面用；資料與稽核照原文。"""
    msg = str(f.message or "")
    m = _CP08.search(msg)
    if m:
        return display_text(f"{m['what']}寫錯：文件寫{m['doc']}，商品是{m['shelf']}")
    return display_text(msg.replace("貨架", "商品"))


def plain(text: str | None) -> str:
    """意見書摘要等 AI 寫的句子：畫面上不出現規則代碼、BLOCK／WARN、「貨架」（資料照原文）。"""
    out = re.sub(r"[（(]?R-[A-Z]+\d+[)）]?[：:、，,]?\s*", "", str(text or ""))
    out = out.replace("程式規則 ", "規則檢查").replace("BLOCK", "要處理").replace("WARN", "提醒").replace("貨架", "商品")
    return display_text(out)


def finding_short(f) -> str:
    """清單用的短標題（意見書處理情形、已處理清單）。"""
    t = finding_title(f)
    return t.split("：", 1)[0] if "：" in t and len(t) > 24 else t


def _cc():
    from ..tools import _compliance_common as cc
    return cc


def _audit(ctx: dict, action: str, case_id: str, detail: dict) -> None:
    from ..auth.deps import actor_of
    from ..wealth import audit
    name, uid = actor_of(ctx["user"], OFFICER)
    audit.append(name, action, case_id, _cc().mask_obj(detail), actor_id=uid)


def _session(ctx: dict, case):
    from ..main import sessions
    s = sessions.get(case.session_id) if case.session_id else None
    if s is None or s.workflow_id != "compliance_review" or s.customer_id != case.case_id:
        s = sessions.create(case.case_id, "compliance_review")
        case.session_id = s.session_id
    s.actor = ctx["user"]
    return s


def _run_turn(session, message: str) -> None:
    from .. import main
    from ..agent import loop
    for _ in loop.run_turn(main.store, session, message):
        pass


class ComplianceFlow(BaseFlow):
    module = "compliance"
    final_label = "送法遵主管核決"

    # ── 資料 ──
    def load(self, subject_id: str, user: dict) -> dict:
        try:
            case = _cc().cp_store().case(subject_id)
        except KeyError:
            raise KeyError(subject_id) from None
        return {"case_id": case.case_id, "user": dict(user or {}), "role": (user or {}).get("role", ""),
                "chosen": "", "comment": "", "decisions": {}, "base_version": case.current().no if case.current() else 0}

    def _case(self, ctx: dict):
        return _cc().cp_store().case(ctx["case_id"])

    def title(self, ctx: dict) -> str:
        case = self._case(ctx)
        return f"{case.case_id} {display_name(case.title)}"

    def _ordered(self, case) -> list:
        return sorted(case.findings, key=lambda f: (SEV_ORDER.get(f.severity, 3), f.finding_id))

    def _current(self, case):
        return next((f for f in self._ordered(case) if f.decision == "pending"), None)

    # ── 每一步 ──
    def components(self, step: str, ctx: dict) -> list:
        case = self._case(ctx)
        if step == "doc_info":
            return [{"type": "form", "id": "info", "data": {"fields": [
                {"key": "doc_type", "label": "文件類型", "value": DOC_TYPE_LABEL.get(case.doc_type, case.doc_type),
                 "options": list(DOC_TYPE_LABEL.values()), "ai": case.doc_type_by != "manual"},
                {"key": "products", "label": "商品", "value": "、".join(case.products or ctx.get("products", [])) or "未辨識", "ai": True},
                {"key": "purpose", "label": "通路／用途", "value": case.purpose, "options": ["DM", "海報", "社群", "話術稿", "其他"],
                 "ai": True},
                {"key": "dept", "label": "送審單位", "value": case.submitter_dept},
            ]}}]
        if step == "findings":
            # F-351：一句中文標題、不出現規則代碼；原文已在中間文件標色，這裡不再貼原文（quote 只留在資料裡）
            order = self._ordered(case)
            f = self._current(case)
            if f is None:
                return [{"type": "lights", "id": "handled", "data": {"items": [
                    {"label": finding_short(x), "light": "green" if x.decision != "pending" else "yellow",
                     "text": DECISION_TEXT.get(x.decision) or (display_text(x.reason) if x.decision == "reject" else "待處理")}
                    for x in order]}}]
            actions = ([ACCEPT] if f.suggestion else []) + list(REJECTS)
            return [{"type": "finding", "id": "finding", "data": {
                "key": f.finding_id, "index": order.index(f) + 1, "total": len(order),
                "title": finding_title(f), "suggestion": display_text(f.suggestion),
                "actions": actions, "decision": ""}}]
        if step == "disclaimers":
            accepted = {x.rule_id for x in case.findings if x.decision in ("accept", "edit")}
            items = []
            for w in case.warnings_check:
                if w.get("ok"):
                    items.append({"label": display_text(w["text"]), "light": "green", "text": "已載明"})
                else:
                    fixed = w.get("rule_id") in accepted
                    items.append({"label": display_text(w["text"]), "light": "yellow" if fixed else "red",
                                  "text": "修訂稿補上" if fixed else "缺漏"})
            seen = set()
            for p in case.product_check:
                k = (p.get("label"), p.get("doc_value"))
                if k in seen:
                    continue
                seen.add(k)
                items.append({"label": f"{p.get('label')}（{p.get('product_id')}）", "light": "green" if p.get("ok") else "red",
                              "text": "一致" if p.get("ok") else f"文件寫「{p.get('doc_value')}」，商品是「{p.get('shelf_value')}」"})
            return [{"type": "lights", "id": "warnings", "data": {"items": items}}]
        if step == "revision":
            v = case.current()
            return [{"type": "calc_card", "id": "recheck", "data": {"items": [
                ["版本", f"v{ctx['base_version']} → v{v.no if v else 0}"],
                ["要處理", f"{case.opinion.block_count} 項"], ["提醒", f"{case.opinion.warn_count} 項"],
                ["建議結論", CONCLUSION_LABEL.get(case.opinion.suggested or "", "—")]]}}]
        if step == "opinion":
            op = case.opinion
            chosen = ctx["chosen"] or op.suggested or ""
            handled = "\n".join(f"{i}. {finding_short(x)}：{'採納' if x.decision in ('accept', 'edit') else '不採用' if x.decision == 'reject' else '未處理'}"
                                for i, x in enumerate(self._ordered(case), 1))
            return [
                {"type": "choice", "id": "conclusion", "data": {"key": "conclusion", "label": "結論",
                                                                  "options": [CONCLUSION_LABEL[c] for c in CONCLUSIONS],
                                                                  "value": CONCLUSION_LABEL.get(chosen, "")}},
                {"type": "doc_preview", "id": "opinion", "data": {"title": f"法遵審查意見書 {case.case_id}", "editable": True, "sections": [
                    {"key": "conclusion_text", "heading": "建議結論", "body": CONCLUSION_LABEL.get(op.suggested or "", "")},
                    {"key": "summary", "heading": "審查摘要", "body": plain(op.summary)},
                    {"key": "handled", "heading": "處理情形", "body": handled},
                    {"key": "comment", "heading": "法遵人員意見", "body": ctx["comment"]},
                ]}}]
        return []

    def summary(self, step: str, ctx: dict) -> str:
        case = self._case(ctx)
        if step == "doc_info":
            return f"{DOC_TYPE_LABEL.get(case.doc_type, case.doc_type)} {case.purpose}・{'、'.join(case.products or ctx.get('products', [])) or '無商品'}"
        if step == "findings":
            return f"{sum(1 for f in case.findings if f.decision != 'pending')} 項已處理"
        if step == "disclaimers":
            ok = sum(1 for w in case.warnings_check if w.get("ok"))
            bad = sum(1 for p in case.product_check if not p.get("ok"))
            return f"警語 {ok}／{len(case.warnings_check)}・商品" + ("資料一致" if not bad else f"不符 {bad} 處")
        if step == "revision":
            v = case.current()
            return f"v{v.no if v else 0}・要處理 {case.opinion.block_count} 項"
        if step == "opinion":
            return f"{CONCLUSION_LABEL.get(ctx['chosen'] or case.opinion.suggested or '', '')}・待主管核決"
        return ""

    def can_next(self, step: str, ctx: dict) -> bool:
        case = self._case(ctx)
        if step == "doc_info":
            return bool(case.doc_type)
        if step == "findings":
            return True  # F-350：未處理的項目不擋，算進建議結論（F-109），最後一步彙總
        if step == "opinion":
            chosen = ctx["chosen"] or case.opinion.suggested
            return bool(chosen) and (chosen == case.opinion.suggested or bool(ctx["comment"].strip()))
        return True

    def stop(self, step: str, ctx: dict):
        case = self._case(ctx)
        if case.locked:
            return (f"{case.case_id} 已核決並鎖定，不能再修改", [])
        return None

    def inputs(self, step: str, ctx: dict):
        case = self._case(ctx)
        if step == "doc_info":
            return (case.doc_type, case.purpose)
        if step in ("findings", "disclaimers", "revision"):
            return (case.doc_type, tuple(sorted(ctx["decisions"].items())))
        return None

    # ── AI 先跑 ──
    def prepare(self, step: str, ctx: dict):
        if step == "doc_info":
            def read() -> str:
                case = self._case(ctx)
                v = case.current()
                return f"{case.title}，{len(v.pages) if v else 0} 頁"

            def classify() -> str:
                from .products import classify_document
                case = self._case(ctx)
                v = case.current()
                r = classify_document(v.pages if v else [], _cc().shelf())
                ctx["products"] = list(r.get("product_ids") or [])
                return f"{DOC_TYPE_LABEL.get(r.get('doc_type') or case.doc_type, '其他')}；商品 {'、'.join(ctx['products']) or '無'}"
            yield Task("get_review_case", read)
            yield Task("classify_document", classify)
        elif step == "findings":
            yield Task("ai_review", lambda: self._ai_review(ctx), eta_seconds=10)
        elif step == "disclaimers":
            def check() -> str:
                case = self._case(ctx)
                ok = sum(1 for w in case.warnings_check if w.get("ok"))
                bad = sum(1 for p in case.product_check if not p.get("ok"))
                return f"必要警語 {ok}／{len(case.warnings_check)} 已載明；商品資料不符 {bad} 處"
            yield Task("check_product_facts", check, basis=[{"code": "R-CP03", "title": "基金廣告必要警語", "doc_id": "KB-POL-06"}])
        elif step == "revision":
            yield Task("revise_document", lambda: self._revise(ctx))
        elif step == "opinion":
            def compose() -> str:
                case = self._case(ctx)
                _cc().update_suggested(case)
                return f"建議結論：{CONCLUSION_LABEL.get(case.opinion.suggested or '', '—')}"
            yield Task("compose_opinion", compose)

    def _ai_review(self, ctx: dict) -> str:
        """同 POST /reviews/{id}/run：清掉這一版的 AI 發現後跑一輪 Agent（mock 劇本）。已經初審過就沿用。"""
        cc = _cc()
        case = self._case(ctx)
        if case.status == "pending" or not case.findings:
            session = _session(ctx, case)
            cc.reset_state(session)
            case.findings = [f for f in case.findings if f.source != "ai"]
            for f in case.findings:
                if f.source == "rule+ai":
                    f.source = "rule"
            case.unverified = []
            _run_turn(session, f"請初審 {case.case_id}")
        ctx["base_version"] = case.current().no if case.current() else 0
        b = sum(1 for f in case.findings if f.severity == "BLOCK")
        return f"發現 {len(case.findings)} 項（BLOCK {b}、WARN {len(case.findings) - b}）"

    def _revise(self, ctx: dict) -> str:
        """同 POST /reviews/{id}/revise：採納的套進文字 → 新版本 → 自動重跑全部檢查。"""
        from .opinion import apply_revisions
        cc = _cc()
        case = self._case(ctx)
        chosen = [f for f in case.findings if f.decision in ("accept", "edit")]
        if not chosen:
            return "沒有採納的項目，不需要修訂稿"
        v = case.current()
        nv = cc.cp_store().add_version(case.case_id, apply_revisions(v.pages, case.findings), "revise",
                                       note=f"套用 {len(chosen)} 條：" + "、".join(f.finding_id for f in chosen))
        result = cc.rerun_checks(case)
        if case.status == "pending":
            case.status = "ai_done"
        _audit(ctx, "revise", case.case_id, {"version": nv.no, "applied": [f.finding_id for f in chosen], **result})
        return f"v{nv.no} 產生完成，重跑檢查 BLOCK {result['block_count']}、WARN {result['warn_count']}"

    # ── 對話 ──
    def _chat_ctx(self, ctx: dict) -> dict:
        case = self._case(ctx)
        f = self._current(case)
        return {"n": len(case.findings), "block": case.opinion.block_count,
                "handled": sum(1 for x in case.findings if x.decision != "pending"),
                "quote": (display_text(f.quote)[:14] if f else ""), "suggested": CONCLUSION_LABEL.get(case.opinion.suggested or "", ""),
                "version": case.current().no if case.current() else 0,
                "chosen": CONCLUSION_LABEL.get(ctx["chosen"] or case.opinion.suggested or "", "")}

    def say(self, step: str, ctx: dict):
        return mock_guided.say("compliance", step, self._chat_ctx(ctx))

    def recap(self, step: str, ctx: dict) -> str:
        return mock_guided.recap("compliance", step, self._chat_ctx(ctx))

    def answer(self, text: str, ctx: dict) -> str:
        return mock_guided.compliance_answer(text, self._chat_ctx(ctx))

    # ── 事件（不呼叫模型）──
    def on_event(self, event: str, value: dict, ctx: dict) -> None:
        cc = _cc()
        case = self._case(ctx)
        if case.locked:
            raise GuidedError(f"{case.case_id} 已核決並鎖定，不能再修改")
        cid = value.get("component_id")
        if event == "select" and value.get("option") in OPTION_TYPE:
            case.doc_type, case.purpose = OPTION_TYPE[value["option"]]
            case.doc_type_by = "manual"
            return
        if event == "field" and cid == "info":
            key, v = value.get("field"), str(value.get("value", "")).strip()
            if key == "doc_type":
                code = next((k for k, lab in DOC_TYPE_LABEL.items() if lab == v or k == v), None)
                if code:
                    case.doc_type, case.doc_type_by = code, "manual"
            elif key == "purpose" and v:
                case.purpose = v
            return
        if event == "accept" and cid == "finding" and value.get("key") == "__all__":
            self.accept_all("findings", ctx)
            return
        if event in ("accept", "reject") and cid == "finding":
            f = next((x for x in case.findings if x.finding_id == value.get("key")), None)
            if f is None:
                raise GuidedError("沒有這個發現事項")
            if event == "accept" and not f.suggestion:
                raise GuidedError("這一條沒有建議改法，請選不採用")
            self._decide(ctx, case, f, event, str(value.get("value") or "不採用"))
            return
        if event == "select" and cid == "conclusion":
            code = next((k for k, lab in CONCLUSION_LABEL.items() if lab == value.get("value")), None)
            if code:
                ctx["chosen"] = code
            return
        if event == "field" and cid == "opinion" and value.get("field") == "comment":
            ctx["comment"] = str(value.get("value", ""))

    def _decide(self, ctx: dict, case, f, event: str, reason: str = "") -> None:
        cc = _cc()
        if event == "accept":
            f.decision, f.reason = "accept", ""
        else:
            f.decision, f.reason = "reject", cc.mask(reason or "不採用")
        f.decision_text = ""
        ctx["decisions"][f.finding_id] = f.decision
        cc.update_suggested(case)
        if not case.opinion.reviewer:
            case.opinion.reviewer = ctx["user"].get("name") or OFFICER
        _audit(ctx, "decide_finding", case.case_id, {"finding_id": f.finding_id, "decision": f.decision, "reason": f.reason})

    # ── F-350 步驟不再卡住 ──
    def bulk(self, step: str, ctx: dict) -> bool:
        case = self._case(ctx)
        return step == "findings" and not case.locked and self._current(case) is not None

    def accept_all(self, step: str, ctx: dict) -> None:
        """「全部採用建議」：還沒處理的項目，有建議改法的接受；沒有建議改法的記「不採用：屬事實陳述」（行員之後仍可個別改）。"""
        if step != "findings":
            return
        case = self._case(ctx)
        if case.locked:
            raise GuidedError(f"{case.case_id} 已核決並鎖定，不能再修改")
        for f in self._ordered(case):
            if f.decision == "pending":
                self._decide(ctx, case, f, "accept" if f.suggestion else "reject", REJECTS[0])

    def todo(self, ctx: dict) -> list[dict]:
        case = self._case(ctx)
        return [{"text": finding_title(f), "step": "findings"} for f in self._ordered(case) if f.decision == "pending"]

    def submit(self, ctx: dict) -> str:
        """同 POST /reviews/{id}/submit：存結論與意見 → 待核決 → 跑一輪讓 Agent 跳確認卡（法遵主管按確認）。"""
        cc = _cc()
        case = self._case(ctx)
        chosen = ctx["chosen"] or case.opinion.suggested
        if chosen not in CONCLUSIONS:
            raise GuidedError("請先選擇結論")
        case.opinion.chosen, case.opinion.comment = chosen, cc.mask(ctx["comment"].strip())
        case.opinion.reviewer = case.opinion.reviewer or ctx["user"].get("name") or OFFICER
        if case.status in ("pending", "ai_done"):
            case.status = "awaiting_sign"
        _run_turn(_session(ctx, case), f"請把 {case.case_id} 送主管核決（法遵人員選的結論：{CONCLUSION_LABEL[chosen]}）")
        return f"已送法遵主管核決，結論：{CONCLUSION_LABEL[chosen]}。"


FLOW = ComplianceFlow()
