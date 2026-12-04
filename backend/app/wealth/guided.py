"""財管建議書的引導式工作頁（README 變更 20261204 第 7.1 節；F-290）：`FLOW = WealthFlow()`，共用引擎見 app/guided/engine.py。

這一層只做「步驟定義＋把行員事件轉成既有工具的呼叫」：每一步都呼叫既有工具的 handler
（get_client_profile、analyze_portfolio、build_allocation、run_stress_test、write_section、check_compliance、
submit_for_review…），不複製引擎邏輯，也不改既有的對話流程（舊畫面照樣能用）。
建議書段落用 guided_mock.py 的模板（數字全部來自工具結果，通過 R-W14）。

步驟：1 面談目的 → 2 現況健檢 → 3 選擇方案 → 4 合規確認（BLOCK 自動修正最多 3 輪）→ 5 建議書確認 → 6 送主管覆核。
Agent 提問句是 app/llm/providers/mock_guided.py 的純文字劇本，經 app/guided/texts.py 取用（不直接 import app.llm，T-HN-027）。
鐵律 34（畫面不顯示程式碼）、35（步驟由人推進：field／select／goto／back 不呼叫模型）。
"""
from __future__ import annotations

import re
import uuid
from typing import Any

from ..guided.engine import BaseFlow, GuidedError, Task
from . import guided_mock as gm

TEXT_BLOCKS = {"GR-OUTPUT", "R-W13", "R-W14"}       # 改文字就能修正的 BLOCK；其他 BLOCK 要換方案
MAX_ROUNDS = 3


def _texts():
    from ..guided.texts import script
    return script()


def _wealth():
    from .store import get_wealth_store
    return get_wealth_store()


def _new_session(customer_id: str, user: dict):
    """建議書放在一般的 Agent session（主管覆核清單 /api/review/queue 才看得到）。"""
    try:
        from ..main import sessions
        s = sessions.create(customer_id, "wealth_proposal")
    except Exception:  # 單獨測試 Flow 時
        from ..agent.session import Session
        s = Session(session_id=uuid.uuid4().hex, customer_id=customer_id, workflow_id="wealth_proposal")
    s.actor = user or None
    return s


# ---- 工具呼叫 ----
def _run(ctx: dict, tool: str, args: dict | None = None) -> dict:
    from ..bank.store import BankError
    from ..tools.registry import ToolContext, load_tools
    from .store import WealthError
    tc = ToolContext(store=None, customer_id=ctx["customer_id"], session=ctx["session"])
    try:
        result = load_tools()[tool].handler(dict(args or {}), tc)
    except (BankError, WealthError) as exc:
        raise GuidedError(str(exc)) from exc
    result.pop("_events", None)
    p = ctx["session"].proposal
    if tool == "search_bank_docs" and p is not None:   # 同 Agent 迴圈：搜到的段落才能引用
        for psg in result.get("passages", []):
            p.citations[psg["id"]] = psg
    return result


def _proposal(ctx: dict):
    return ctx["session"].proposal


def _chosen_plan(ctx: dict) -> dict:
    p, pid = _proposal(ctx), ctx["v"]["plan"].get("plan_id")
    return (p.plans.get(pid) if p and pid else None) or {}


def _write_text(ctx: dict, sid: str, text: str, addresses: list[str] | None = None) -> dict:
    args = {"section_id": sid, "text": text, "addresses": addresses or []}
    r = _run(ctx, "write_section", args)
    if r.get("status") == "rejected":   # 數字找不到來源：改成不含數字的保守寫法（同 mock 劇本）
        args["text"] = re.sub(r"[0-9０-９][0-9,，.．%％]*", "", text)
        r = _run(ctx, "write_section", args)
    return r


def _write(ctx: dict, sid: str, first_draft: bool = False) -> dict:
    plan = _chosen_plan(ctx)
    cite = next((c for c in (_proposal(ctx).citations or {}) if c.startswith("KB-POL-02")), "")
    data = {"profile": ctx["d"].get("profile"), "analysis": ctx["d"].get("analysis"),
            "goal": ctx["d"].get("plan_goals", {}).get(plan.get("plan_id", ""), {}), "plan": plan, "cite": cite,
            "customer_id": ctx["customer_id"], "warns": ctx["d"].get("warns", []),
            "answers": ctx["v"]["compliance"].get("answers", {})}
    text, addresses = gm.section_text(sid, data, first_draft=first_draft)
    return _write_text(ctx, sid, text, addresses)


def _check(ctx: dict) -> dict:
    return _run(ctx, "check_compliance", {"plan_id": _proposal(ctx).recommended_plan_id})


def _max_rr(plan: dict) -> int:
    store = _wealth()
    return max((store.product(i["product_id"])["rr"] for i in plan.get("items", []) if i["product_id"] != "deposit"),
               default=0)


def _short(plan: dict) -> str:
    return str(plan.get("name", "")).split("：")[0]


def _achievement(goal: dict) -> float | None:
    """達成率（由 plan_goal 結果換算）：提領型＝可支應年數／目標年數；累積型＝期末金額／目標金額。上限 100%。"""
    if goal.get("mode") == "withdrawal":
        if goal.get("sustainable_indefinitely"):
            return 1.0
        years, ys = gm.dig(goal, "inputs.years", default=0) or 0, goal.get("years_sustainable")
        return None if not years or ys is None else min(1.0, ys / years)
    target = goal.get("target_amount") or gm.dig(goal, "inputs.target_amount", default=0)
    if not target or goal.get("projected_value") is None:
        return None
    return min(1.0, goal["projected_value"] / target)


def _goal_args(v: dict, plan: dict) -> dict:
    gtype = gm.GOAL_ENGINE_TYPE.get(v.get("goal_type", ""), "growth")
    args = {"goal_type": gtype, "years": float(v.get("years") or 10),
            "current_amount": float(plan.get("total_amount") or v.get("current_amount") or 0),
            "assumed_return": max(0.0, float(gm.dig(plan, "metrics.annual_return", default=0) or 0))}
    if gtype == "retirement_income":
        args["monthly_withdrawal"] = float(v.get("monthly_withdrawal") or 0)
    else:
        args["target_amount"] = float(v.get("target_amount") or 0)
        args["monthly_contribution"] = float(v.get("monthly_contribution") or 0)
    return args


def _alternative_plan(ctx: dict) -> dict | None:
    """BLOCK 來自商品時：從候選方案挑沒有超出等級商品的（取 PRR 最高者）。"""
    p, limit, store = _proposal(ctx), ctx["d"]["analysis"]["risk_limit"], _wealth()
    ok = [p.plans[pid] for pid in ctx["d"].get("plan_ids", []) if pid != p.recommended_plan_id
          and all(store.product(i["product_id"])["rr"] <= limit for i in p.plans[pid]["items"] if i["product_id"] != "deposit")]
    return max(ok, key=lambda x: x["prr"]["prr"], default=None)


def _rule_basis(check: dict) -> list[dict]:
    seen, out = set(), []
    for r in check.get("results", []):
        if r.get("status") == "fail":
            for b in r.get("basis") or []:
                if (r["rule_id"], b) not in seen:
                    seen.add((r["rule_id"], b))
                    out.append({"code": r["rule_id"], "title": r.get("title", ""), "doc_id": b})
    return out


def _warn_results(ctx: dict) -> list[dict]:
    check = _proposal(ctx).latest_check or {}
    return [r for r in check.get("results", []) if r.get("status") == "fail" and r.get("severity") == "WARN"]


# ---- 各步驟的「AI 先跑」 ----
def _prep_purpose(ctx: dict) -> str:
    prof = _run(ctx, "get_client_profile")
    ctx["d"]["profile"] = prof
    kyc = prof["kyc"]
    if not prof.get("kyc_expired"):
        goal = (prof.get("goals") or [{}])[0]
        v = ctx["v"]["purpose"]
        v.setdefault("years", goal.get("years") or kyc.get("horizon_years") or 10)
        v.setdefault("current_amount", goal.get("current_amount") or prof.get("investable_assets", 0))
        for k in ("monthly_withdrawal", "target_amount", "monthly_contribution"):
            v.setdefault(k, goal.get(k) or 0)
        ctx["d"]["ai_filled"] = {k for k in v if v.get(k)}
    return f"{prof['age']} 歲，{kyc['risk_profile']}型，KYC 到期日 {kyc['expires_on']}"


def _prep_holdings(ctx: dict) -> str:
    h = _run(ctx, "get_holdings")
    ctx["d"]["holdings"] = h
    return f"{len(h['holdings'])} 筆，合計{gm.wan(h['total_twd'])}"


def _prep_analysis(ctx: dict) -> str:
    a = _run(ctx, "analyze_portfolio")
    ctx["d"]["analysis"] = a
    prr, limit = a["prr"]["prr"], a["risk_limit"]
    top = max((x["weight"] for x in a["concentration"].get("products_over", [])), default=None)
    line = (f"現況 PRR {prr} 超出客戶屬性 {prr - limit} 級" if prr > limit else f"現況 PRR {prr}，在 RR{limit} 以內")
    ctx["health_line"] = line + (f"，單一商品占 {gm.pct(top, 0)}。" if top else "。")
    return f"PRR {prr}（客戶上限 RR{limit}），超出等級商品 {len(a['over_limit_products'])} 檔"


def _prep_docs(ctx: dict) -> str:
    n = 0
    for q in ("商品適合度 風險屬性與 RR 對照 PRR", "高齡客戶 推介 RR5 商品 閉鎖期 定存到期"):
        n += len(_run(ctx, "search_bank_docs", {"query": q}).get("passages", []))
    return f"適合度與高齡客戶規定 {n} 段"


def _prep_products(ctx: dict) -> str:
    limit, years = ctx["d"]["analysis"]["risk_limit"], int(ctx["v"]["purpose"].get("years") or 10)
    sp = _run(ctx, "search_products", {"max_rr": limit, "max_maturity_months": years * 12})
    ctx["d"].update(plan_ids=[], plan_goals={})
    return f"RR{limit} 以內、期限 {years} 年內共 {sp.get('count', 0)} 檔"


def _prep_one_plan(ctx: dict, name: str, weights: dict) -> str:
    funding = (["time_deposit_matured"] if any(x.get("deposit_type") == "time" for x in ctx["d"]["holdings"]["holdings"])
               else [])
    b = _run(ctx, "build_allocation", {"name": name, "weights": weights, "funding_sources": funding})
    st = _run(ctx, "run_stress_test", {"plan_id": b["plan_id"]})
    ctx["d"]["plan_goals"][b["plan_id"]] = _run(ctx, "plan_goal", _goal_args(ctx["v"]["purpose"], b))
    ctx["d"]["plan_ids"].append(b["plan_id"])
    worst = min((s.get("loss_pct", 0) for s in st.get("scenarios", [])), default=0)
    return f"{_short(b)}組合 PRR {b['prr']['prr']}，最不利情境跌幅 {gm.pct(worst)}"


def _prep_plan_done(ctx: dict) -> None:
    d, v = ctx["d"], ctx["v"]["plan"]
    if v.get("plan_id") not in d["plan_ids"]:
        v.pop("plan_id", None)
    goals = [_achievement(d["plan_goals"][pid]) for pid in d["plan_ids"]]
    unreachable = bool(goals) and all(g is not None and g < 1 for g in goals)
    ctx["plan_line"] = ("目標無法完全達成時，應調整目標或每月投入，不提高風險。" if unreachable
                        else f"已產生 {len(d['plan_ids'])} 個方案，均已完成壓力測試。")


def _prep_draft(ctx: dict) -> str:
    p = _proposal(ctx)
    p.recommended_plan_id = ctx["v"]["plan"]["plan_id"]
    first = not any(p.sections[s].text for s in gm.DRAFT_ORDER)
    for sid in gm.DRAFT_ORDER:
        _write(ctx, sid, first_draft=first)
    return "第 1～6、9 段初稿"


def _prep_check_loop(ctx: dict) -> str:
    p = _proposal(ctx)
    check, rounds, notes = _check(ctx), 0, []
    while check.get("block_count") and rounds < MAX_ROUNDS - 1:
        rounds += 1
        blocks = check.get("blocks", [])
        alt = _alternative_plan(ctx) if any(b not in TEXT_BLOCKS for b in blocks) else None
        if alt:
            notes.append(f"第 {check['round']} 輪擋下 {'、'.join(blocks)}，{_short(_chosen_plan(ctx))}改為{_short(alt)}")
            ctx["v"]["plan"]["plan_id"] = alt["plan_id"]
            p.recommended_plan_id = alt["plan_id"]
            for sid in ("s3_goal",) + gm.PLAN_SECTIONS:
                _write(ctx, sid)
        else:
            notes.append(f"第 {check['round']} 輪擋下 {'、'.join(blocks)}，已改寫文字")
        for sid in gm.DRAFT_ORDER:
            _write(ctx, sid)
        check = _check(ctx)
    ctx["d"].update(rounds=rounds, warns=list(check.get("warns", [])), blocks=check.get("block_count", 0))
    answers = ctx["v"]["compliance"].setdefault("answers", {})
    for w in list(answers):
        if w not in ctx["d"]["warns"]:
            answers.pop(w)
    plan = _chosen_plan(ctx)
    warns = _warn_results(ctx)
    head = f"已選定{_short(plan)}（最高 RR{_max_rr(plan)}）。" + (f"自動修正 {rounds} 輪，" if rounds else "")
    # 第五份 F-348：對話不出現 BLOCK／WARN 代碼，改中文；F-350：仍有必須修正項目時不擋下一步，送出前才擋
    if check.get("block_count"):
        ctx["compliance_line"] = head + f"仍有 {check['block_count']} 項必須修正，送出前需改選方案。"
    elif warns:
        w = warns[0]
        ctx["compliance_line"] = gm.fit(head + f"{len(warns)} 項需補充說明，例如「{w['title']}」。",
                                        head + f"{len(warns)} 項需補充說明。",
                                        f"合規檢查有 {len(warns)} 項需補充說明。")
    else:
        ctx["compliance_line"] = head + "合規檢查通過。"
    return "；".join(notes + [f"第 {check['round']} 輪：BLOCK {check.get('block_count', 0)}、WARN {check.get('warn_count', 0)}"])


def _prep_update(ctx: dict) -> str:
    _write(ctx, "s7_suitability")
    plan, prof = _chosen_plan(ctx), ctx["d"]["profile"]
    worst = min((s["worst_value"] for s in (plan.get("stress") or {}).get("scenarios", [])
                 if isinstance(s.get("worst_value"), (int, float))), default=None)
    _write_text(ctx, "client_summary", gm.client_summary(prof["name"], prof["kyc"]["risk_profile"], plan, worst))
    _write_text(ctx, "talking_points", gm.talking_points(prof["kyc"]["risk_profile"], plan.get("plan_id", ""),
                                                         ctx["d"].get("warns", [])))
    return "第七段適合度說明、客戶版摘要、面談重點"


def _prep_recheck(ctx: dict) -> str:
    check = _check(ctx)
    ctx["version"] = ctx.get("version", 0) + 1
    ctx["blocks"] = check.get("block_count", 0)
    return f"第 {check['round']} 輪：BLOCK {check.get('block_count', 0)}、WARN {check.get('warn_count', 0)}"


def _prep_card(ctx: dict) -> str:
    from ..bank.store import BankError
    from ..tools.registry import ToolContext, load_tools
    tc = ToolContext(store=None, customer_id=ctx["customer_id"], session=ctx["session"])
    try:
        ctx["card"] = load_tools()["submit_for_review"].describe_action({}, tc)
        ctx.pop("card_error", None)
    except BankError as exc:
        ctx["card"], ctx["card_error"] = None, str(exc)
    ctx["v"]["submit"].pop("confirmed", None)
    return "確認卡：客戶、方案、合規結果"


def _card_field(label: str, value: Any) -> list:
    """第五份 F-348：確認卡上的規則代碼、BLOCK／WARN 換成中文（確認卡資料本身不改）。"""
    text = str(value)
    text = re.sub(r"BLOCK (\d+)", r"必須修正 \1 項", text)
    text = re.sub(r"WARN (\d+)", r"需補充說明 \1 項", text)
    if re.match(r"^R-[A-Z]+\d+", str(label)):
        label = "合規提醒"
        text = re.sub(r"[（(][a-z_]+[)）]", "", text)
    return [label, text]


class WealthFlow(BaseFlow):
    module = "wealth"
    final_label = "送主管覆核"

    # ── 資料 ──
    def load(self, subject_id: str, user: dict) -> dict:
        from .store import WealthError
        try:
            _wealth().client(subject_id)
        except WealthError as exc:
            raise KeyError(subject_id) from exc
        return {"customer_id": subject_id, "user": user, "session": _new_session(subject_id, user),
                "v": {s: {} for s in ("purpose", "health", "plan", "compliance", "proposal", "submit")},
                "d": {}, "name": _wealth().client(subject_id)["name"], "version": 0}

    def title(self, ctx: dict) -> str:
        return ctx["name"]

    # ── 必填／依賴／停止 ──
    def can_next(self, step: str, ctx: dict) -> bool:
        v, d = ctx["v"][step], ctx["d"]
        if step == "purpose":
            g = v.get("goal_type")
            return (g in gm.GOAL_LABEL and bool(v.get("years"))
                    and not (g == "retirement_income" and not v.get("monthly_withdrawal"))
                    and not (g == "education" and not v.get("target_amount")))
        if step == "plan":
            return v.get("plan_id") in d.get("plan_ids", [])
        if step == "submit":
            return bool(ctx.get("card")) and v.get("confirmed") is True
        # 第五份 F-350：現況健檢、合規確認、建議書確認的未處理項目不擋「下一步」（列進 todo；送出時才由 blockers 擋）
        return True

    # ── 第五份 F-350：最後一步彙總與關卡 ──
    def _blocks(self, ctx: dict) -> int:
        return int(ctx["blocks"] if "blocks" in ctx else ctx["d"].get("blocks", 0) or 0)

    def _unanswered(self, ctx: dict) -> list[str]:
        answers = ctx["v"]["compliance"].get("answers", {})
        return [w for w in ctx["d"].get("warns", []) if not str(answers.get(w, "")).strip()]

    def blockers(self, ctx: dict) -> list[dict]:
        """送出還會擋的：合規檢查仍有必須修正的項目（BLOCK）；合規提醒沒補充說明（既有規則：沒說明的 WARN 送出時算 BLOCK）。
        KYC 過期照舊停在步驟 1（stop）。"""
        out = []
        if self._blocks(ctx) and not self._unanswered(ctx):
            out.append({"text": f"合規檢查仍有 {self._blocks(ctx)} 項必須修正，請改選方案", "step": "plan"})
        if self._unanswered(ctx):
            out.append({"text": f"還有 {len(self._unanswered(ctx))} 項合規提醒需要補充說明", "step": "compliance"})
        return out

    def todo(self, ctx: dict) -> list[dict]:
        v = ctx["v"]
        out = []
        if not v["proposal"].get("confirm"):
            out.append({"text": "建議書內容尚未確認", "step": "proposal"})
        return out

    def bulk(self, step: str, ctx: dict) -> bool:
        return step == "compliance" and bool(self._unanswered(ctx))

    def accept_all(self, step: str, ctx: dict) -> None:
        """合規確認「全部採用建議」：還沒補充說明的提醒都用預備說明（同對話選項「已確認客戶理解風險並同意」）。"""
        if step != "compliance":
            return
        answers = ctx["v"]["compliance"].setdefault("answers", {})
        for w in self._unanswered(ctx):
            answers[w] = gm.warn_note(w)

    def inputs(self, step: str, ctx: dict) -> Any:
        order = ("purpose", "health", "plan", "compliance", "proposal", "submit")
        keys = {"purpose": ("goal_type", "years", "monthly_withdrawal", "target_amount", "current_amount",
                            "monthly_contribution"), "health": ("focus",), "plan": ("plan_id",),
                "compliance": ("answers",), "proposal": ("confirm",), "submit": ()}
        out = []
        for s in order[: order.index(step) + 1]:
            out.append(tuple(repr(ctx["v"][s].get(k)) for k in keys[s]))
        if order.index(step) >= order.index("proposal"):
            out.append(ctx.get("edits", 0))
        return tuple(out)

    def stop(self, step: str, ctx: dict):
        prof = ctx["d"].get("profile") or {}
        if step == "purpose" and prof.get("kyc_expired"):
            return (f"KYC 已於 {prof['kyc']['expires_on']} 到期，需先重做 KYC",
                    [{"label": "通知客戶重做 KYC", "event": "accept", "value": {"action": "notify_kyc"}}])
        # 第五份 F-350：合規仍有 BLOCK 不再停在步驟 4，改在送出那一步由 blockers 擋（一句中文＋前往處理）
        if step == "submit" and ctx.get("card_error") and not self.blockers(ctx):
            return (ctx["card_error"][:60], [])
        return None

    # ── AI 先跑 ──
    def prepare(self, step: str, ctx: dict):
        if step == "purpose":
            yield Task("get_client_profile", lambda: _prep_purpose(ctx))
        elif step == "health":
            yield Task("get_holdings", lambda: _prep_holdings(ctx))
            yield Task("analyze_portfolio", lambda: _prep_analysis(ctx))
        elif step == "plan":
            yield Task("search_bank_docs", lambda: _prep_docs(ctx), activity="查詢適合度與高齡客戶規定")
            yield Task("search_products", lambda: _prep_products(ctx))
            limit = ctx["d"]["analysis"]["risk_limit"]
            cands = gm.plan_candidates(ctx["customer_id"], limit)
            for i, (name, weights) in enumerate(cands):
                def one(name=name, weights=weights, last=(i == len(cands) - 1)):
                    line = _prep_one_plan(ctx, name, weights)
                    if last:
                        _prep_plan_done(ctx)
                    return line
                yield Task("build_allocation", one, activity=f"{name.split('：')[0]}：配置、壓力測試、目標試算")
        elif step == "compliance":
            yield Task("write_section", lambda: _prep_draft(ctx), activity="撰寫建議書初稿")
            yield Task("check_compliance", lambda: _prep_check_loop(ctx),
                       activity="自動修正必須修正的項目", basis=[])
        elif step == "proposal":
            yield Task("write_section", lambda: _prep_update(ctx), activity="依補充說明更新內容")
            yield Task("check_compliance", lambda: _prep_recheck(ctx), activity="重新檢查")
        elif step == "submit":
            yield Task("get_proposal", lambda: _prep_card(ctx), activity="整理確認卡")

    # ── 對話 ──
    def say(self, step: str, ctx: dict):
        if step == "purpose" and self.stop("purpose", ctx):
            exp = ctx["d"]["profile"]["kyc"]["expires_on"]
            return gm.fit(f"{ctx['name']}的 KYC 已於 {exp} 到期，需先重做 KYC，暫停產出建議書。"), []
        text, options = _texts().say("wealth", step, ctx)
        if step == "plan":
            options = [_short(_proposal(ctx).plans[pid]) for pid in ctx["d"].get("plan_ids", [])][:4]
        elif step == "compliance":
            warns = ctx["d"].get("warns", [])
            options = ([gm.DEFAULT_WARN_NOTE.rstrip("。"), gm.CUSTOM] if warns and not ctx["d"].get("blocks")
                       else (["回到選擇方案", "查看合規結果"] if ctx["d"].get("blocks") else ["下一步", "回上一步"]))
        return gm.fit(text), options

    def recap(self, step: str, ctx: dict) -> str:
        return _texts().recap("wealth", step, ctx)

    def answer(self, text: str, ctx: dict) -> str:
        return _texts().wealth_answer(text, ctx)

    # ── 事件（不呼叫模型）──
    def on_event(self, event: str, value: dict, ctx: dict) -> None:
        v, d = ctx["v"], ctx["d"]
        cid = value.get("component_id", "")
        p = _proposal(ctx)
        if p is not None and p.locked:
            raise GuidedError("建議書已送出，已鎖定不能修改")
        if event == "accept" and value.get("action") == "notify_kyc":
            from . import audit
            audit.append((ctx.get("user") or {}).get("name") or "周理專（虛構）", "notify_kyc",
                         f"KYC-{ctx['customer_id']}", {"customer_id": ctx["customer_id"]})
            d["kyc_notified"] = True
            return
        if "option" in value:   # 對話選項按鈕
            self._option(str(value["option"]), str(value.get("step", "")), ctx)
            return
        if event == "field" and cid == "purpose_form":
            key, val = value.get("field"), value.get("value")
            if key == "goal_type":
                val = self._goal_value(val)
            elif key in ("years", "monthly_withdrawal", "target_amount", "current_amount", "monthly_contribution"):
                try:
                    val = float(val)
                except (TypeError, ValueError):
                    raise GuidedError("請輸入數字") from None
                if val < 0:
                    raise GuidedError("不能是負數")
            else:
                raise GuidedError("沒有這個欄位")
            v["purpose"][key] = val
            d.get("ai_filled", set()).discard(key)
        elif event == "select" and cid == "purpose_goal":
            v["purpose"]["goal_type"] = self._goal_value(value.get("value"))
        elif event == "select" and cid == "focus":
            v["health"]["focus"] = self._label_value(gm.HEALTH_FOCUS, value.get("value"))
        elif event == "select" and cid == "plan_cards":
            if value.get("value") not in d.get("plan_ids", []):
                raise GuidedError("沒有這個方案")
            v["plan"]["plan_id"] = value["value"]
        elif event == "answer" and cid == "warn_qa":
            key = value.get("key")
            if key not in d.get("warns", []):
                raise GuidedError("不是這次要補充說明的項目")
            text = str(value.get("value", "")).strip()
            v["compliance"].setdefault("answers", {})[key] = gm.warn_note(key) if text == gm.DEFAULT_WARN_NOTE else text
        elif event == "select" and cid == "confirm":
            v["proposal"]["confirm"] = self._label_value(gm.CONFIRM_OPTIONS, value.get("value"))
        elif event == "field" and cid == "proposal_doc":
            self._edit_section(ctx, str(value.get("field", "")), str(value.get("value", "")))
        elif event == "select" and cid == "submit_confirm":
            v["submit"]["confirmed"] = value.get("value") in ("confirm", "確認送出")
        else:
            raise GuidedError("不支援的操作")

    @staticmethod
    def _goal_value(val: Any) -> str:
        for value, label, _ in gm.GOAL_OPTIONS:
            if val in (value, label):
                return value
        raise GuidedError("面談目的不在選項內")

    @staticmethod
    def _label_value(pairs, val: Any) -> str:
        for value, label in pairs:
            if val in (value, label):
                return value
        raise GuidedError("選項不正確")

    def _option(self, option: str, step: str, ctx: dict) -> None:
        v, d = ctx["v"], ctx["d"]
        if option in gm.GOAL_LABEL.values():
            v["purpose"]["goal_type"] = self._goal_value(option)
        elif option in dict(gm.HEALTH_FOCUS).values():
            v["health"]["focus"] = self._label_value(gm.HEALTH_FOCUS, option)
        elif option in dict(gm.CONFIRM_OPTIONS).values():
            v["proposal"]["confirm"] = self._label_value(gm.CONFIRM_OPTIONS, option)
        elif option == gm.DEFAULT_WARN_NOTE.rstrip("。"):   # 每個 WARN 都用預備說明
            for w in d.get("warns", []):
                v["compliance"].setdefault("answers", {}).setdefault(w, gm.warn_note(w))
        elif option in (gm.CUSTOM, "查看合規結果", "下一步", "回上一步", "回到選擇方案"):
            return   # 只是把焦點放到卡片（引擎會設 focus）；前進、回上一步用步驟按鈕
        else:
            p = _proposal(ctx)
            pid = next((x for x in d.get("plan_ids", []) if _short(p.plans[x]) == option), None)
            if pid is None:
                raise GuidedError("選項不正確")
            v["plan"]["plan_id"] = pid

    def _edit_section(self, ctx: dict, section_id: str, text: str) -> None:
        """步驟 5 直接改字 → 段落檢查＋重跑合規檢查（同 PATCH /api/proposals/…/sections，純程式）。"""
        from ..tools.write_section import apply_text
        from .proposal import WRITABLE
        if section_id not in WRITABLE:
            raise GuidedError("這一段不能改")
        p = _proposal(ctx)
        apply_text(p, _wealth(), section_id, text, p.sections[section_id].addresses, "advisor")
        check = _check(ctx)
        ctx["blocks"] = check.get("block_count", 0) or len(p.unaddressed_warns())
        ctx["edits"] = ctx.get("edits", 0) + 1
        ctx["version"] = ctx.get("version", 0) + 1

    def submit(self, ctx: dict) -> str:
        from ..bank.store import BankError
        from ..tools.registry import ToolContext, load_tools
        if ctx["v"]["submit"].get("confirmed") is not True:
            raise GuidedError("送出前請先確認")
        tc = ToolContext(store=None, customer_id=ctx["customer_id"], session=ctx["session"])
        try:
            r = load_tools()["submit_for_review"].handler({"note": "引導式工作頁送出"}, tc)
        except BankError as exc:
            raise GuidedError(str(exc)) from exc
        return gm.fit(f"已送出主管覆核（{r['proposal_id']}），建議書已鎖定。")

    # ── 畫面 ──
    def summary(self, step: str, ctx: dict) -> str:
        d, v, p = ctx["d"], ctx["v"][step], _proposal(ctx)
        if step == "purpose" and v.get("goal_type"):
            return gm.summary_purpose(v)
        if step == "health" and "analysis" in d:
            a = d["analysis"]
            over = max(0, a["prr"]["prr"] - a["risk_limit"])
            top = max((x["weight"] for x in a["concentration"].get("products_over", [])), default=None)
            parts = ([f"風險超標 {over} 級"] if over else []) + ([f"集中度 {gm.pct(top, 0)}"] if top else [])
            return "・".join(parts) or "無超標項目"
        if step == "plan" and v.get("plan_id") and p:
            plan = _chosen_plan(ctx)
            ach = _achievement(d["plan_goals"].get(plan.get("plan_id"), {}))
            return (f"{_short(plan)}・RR{_max_rr(plan)}" + (f"・達成率 {gm.pct(ach, 0)}" if ach is not None else ""))[:30]
        if step == "compliance" and p and p.latest_check:
            n, left = len(d.get("warns", [])), len(self._unanswered(ctx))
            if d.get("blocks"):
                return f"{d['blocks']} 項必須修正"
            return (f"{n} 項需補充說明" + ("・已說明" if not left else f"・{left} 項未說明")) if n else "合規檢查通過"
        if step == "proposal":
            return f"建議書 v{ctx.get('version', 0)} 已確認"
        if step == "submit" and p is not None:
            return p.public()["status_label"]
        return ""

    def components(self, step: str, ctx: dict) -> list:
        d, v, p = ctx["d"], ctx["v"][step], _proposal(ctx)
        if "profile" not in d or self.stop("purpose", ctx):
            return []
        if step == "purpose":
            filled = d.get("ai_filled", set())
            g = v.get("goal_type")
            fields = []
            if g in (None, "retirement_income"):
                fields.append({"key": "monthly_withdrawal", "label": "每月提領（元）", "value": v.get("monthly_withdrawal"),
                               "ai": "monthly_withdrawal" in filled})
            if g in ("education", "growth", "deposit_reallocation"):
                fields += [{"key": "target_amount", "label": "目標金額（元）", "value": v.get("target_amount"),
                            "ai": "target_amount" in filled},
                           {"key": "monthly_contribution", "label": "每月投入（元）", "value": v.get("monthly_contribution"),
                            "ai": "monthly_contribution" in filled}]
            fields += [{"key": "years", "label": "年限（年）", "value": v.get("years"), "ai": "years" in filled},
                       {"key": "current_amount", "label": "可投入金額（元）", "value": v.get("current_amount"),
                        "ai": "current_amount" in filled}]
            return [{"type": "choice", "id": "purpose_goal",
                     "data": {"label": "目標類型", "options": [label for _, label, _ in gm.GOAL_OPTIONS],
                              "value": gm.GOAL_LABEL.get(g, "")}},
                    {"type": "form", "id": "purpose_form", "data": {"fields": fields}},
                    {"type": "calc_card", "id": "purpose_note",
                     "data": {"items": [["上次面談紀錄", d["profile"].get("last_meeting_note") or "—"]]}}]
        if step == "health" and "analysis" in d:
            a = d["analysis"]
            prr, limit, conc, dep = a["prr"]["prr"], a["risk_limit"], a["concentration"], a["deposits"]
            top = max((x["weight"] for x in conc.get("products_over", [])), default=None)
            # 第五份：每項一行「狀態詞＋項目＋數字」，細節（text）放 detail 點開才看
            lights = [
                {"label": f"風險等級 PRR {prr}" + (f"，超出 {prr - limit} 級" if prr > limit else ""),
                 "light": "yellow" if prr > limit else "green",
                 "text": f"PRR {prr}，客戶上限 RR{limit}" + (f"，超出 {prr - limit} 級" if prr > limit else "")},
                {"label": f"單一商品集中度 {gm.pct(top, 0)}" if top else "單一商品集中度",
                 "light": "yellow" if top else "green",
                 "text": (f"{'、'.join(x['key'] for x in conc['products_over'])} 占 {gm.pct(top, 0)}，上限 "
                          f"{gm.pct(conc['single_product_max'], 0)}") if top else "未超過上限"},
                {"label": f"流動性 {dep.get('months_of_expense')} 個月", "light": "green" if dep.get("enough") else "yellow",
                 "text": f"存款可支應 {dep.get('months_of_expense')} 個月支出（建議 {dep.get('required_months')} 個月）"
                         + "".join(f"；定存 {t['maturity_date']} 到期" for t in dep.get("time_deposits", []))},
                {"label": f"費用 年 NT${a['annual_fees']['total_twd']:,}", "light": "green",
                 "text": f"年費用 NT${a['annual_fees']['total_twd']:,}（{gm.pct(a['annual_fees']['pct_of_total'])}）"},
            ]
            for x in lights:
                x["detail"] = x["text"]
            if v.get("focus") == "flags":
                lights = [x for x in lights if x["light"] != "green"]
            alloc = [[f"配置：{gm.ASSET_LABEL.get(x['key'], x['key'])}", gm.pct(x["weight"], 0)]
                     for x in a["allocation"]["asset_class"]]
            return [{"type": "lights", "id": "health_lights", "data": {"items": lights}},
                    {"type": "calc_card", "id": "health_calc",
                     "data": {"items": [["可投資資產", gm.wan(d["profile"]["investable_assets"])],
                                        ["目前持有合計", gm.wan(a["total_amount_twd"])]] + alloc}},
                    {"type": "choice", "id": "focus",
                     "data": {"label": "健檢結果是否列為面談重點", "options": [b for _, b in gm.HEALTH_FOCUS],
                              "value": dict(gm.HEALTH_FOCUS).get(v.get("focus"), "")}}]
        if step == "plan" and d.get("plan_ids") and p:
            return [{"type": "cards", "id": "plan_cards", "data": {"value": v.get("plan_id"), "items": self._cards(ctx)}}]
        if step == "compliance" and p and p.latest_check:
            check = p.latest_check
            # 第五份 F-348：不顯示規則代碼（rule_id 留在資料裡）；說明放 detail 點開才看
            lights = [{"label": r.get("title") or "合規檢查",
                       "light": ("red" if r.get("severity") == "BLOCK" else "yellow") if r.get("status") == "fail" else "green",
                       "text": r.get("message", ""),
                       **({"detail": r["message"]} if r.get("status") == "fail" and r.get("message") else {})}
                      for r in check.get("results", []) if r.get("status") != "error"
                      and not str(r.get("rule_id", "")).startswith("GR-")]   # Guardrails 層只在系統狀態看（同授信）
            lights.sort(key=lambda x: {"red": 0, "yellow": 1, "green": 2}[x["light"]])
            comps = [{"type": "lights", "id": "compliance_lights", "data": {"items": lights}}]
            answers = v.get("answers", {})
            by_id = {r["rule_id"]: r for r in check.get("results", [])}
            if d.get("warns"):
                comps.append({"type": "qa", "id": "warn_qa", "data": {"items": [
                    {"key": w, "question": f"「{by_id.get(w, {}).get('title', w)}」需補充說明",
                     "choices": [gm.warn_note(w), gm.DEFAULT_WARN_NOTE], "answer": answers.get(w, "")}
                    for w in d["warns"]]}})
            return comps
        if step == "proposal" and p:
            p.refresh_generated(_wealth())
            main = [s for s in p.sections.values() if s.section_id not in ("client_summary", "talking_points")]
            extra = [s for s in p.sections.values() if s.section_id in ("client_summary", "talking_points")]
            return [{"type": "doc_preview", "id": "proposal_doc",
                     "data": {"title": f"投資建議書 v{ctx.get('version', 0)}", "editable": not p.locked,
                              "sections": [{"key": s.section_id, "heading": s.title, "body": s.text} for s in main]}},
                    {"type": "doc_preview", "id": "proposal_extra",
                     "data": {"title": "客戶版摘要與面談重點", "editable": False,
                              "sections": [{"key": s.section_id, "heading": s.title, "body": s.text} for s in extra]}},
                    {"type": "choice", "id": "confirm",
                     "data": {"label": "建議書是否確認", "options": [b for _, b in gm.CONFIRM_OPTIONS],
                              "value": dict(gm.CONFIRM_OPTIONS).get(v.get("confirm"), "")}}]
        if step == "submit" and ctx.get("card"):
            card = ctx["card"]
            return [{"type": "calc_card", "id": "submit_card",
                     "data": {"items": [_card_field(f["label"], f["value"]) for f in card.get("fields", [])]}},
                    {"type": "choice", "id": "submit_confirm",
                     "data": {"label": "已核對確認卡內容", "options": ["確認送出"],
                              "value": "確認送出" if v.get("confirmed") else ""}}]
        return []

    def _cards(self, ctx: dict) -> list[dict]:
        p, d = _proposal(ctx), ctx["d"]
        limit = d["analysis"]["risk_limit"]
        cards = []
        for pid in d["plan_ids"]:
            plan, goal = p.plans[pid], d["plan_goals"].get(pid, {})
            ach, rr = _achievement(goal), _max_rr(plan)
            nums = [["預期達成率", gm.pct(ach, 0) if ach is not None else "—"],
                    ["歷史最大跌幅", gm.pct(gm.dig(plan, "metrics.max_drawdown"))],
                    ["最高 RR", f"RR{rr}"], ["組合風險等級", f"PRR {plan['prr']['prr']}"]]
            if goal.get("mode") == "withdrawal" and goal.get("years_sustainable") is not None:
                nums.insert(1, ["可支應年數", f"{goal['years_sustainable']:.1f} 年"])
            lines = [f"{i.get('name', i['product_id'])} {i['weight'] * 100:.0f}%" for i in plan.get("items", [])]
            lines += [f"壓力測試・{sc['name']}：{gm.pct(sc.get('loss_pct'))}"
                      for sc in (plan.get("stress") or {}).get("scenarios", [])]
            if rr > limit:
                lines.insert(0, "含超出客戶風險屬性上限的商品")
            cards.append({"id": pid, "title": plan["name"], "nums": nums, "lines": lines,
                          "light": "yellow" if rr > limit else "green"})
        return cards


FLOW = WealthFlow()
