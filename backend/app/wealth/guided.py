"""財管建議書的引導式工作頁（README 變更 20261204 第 7.1 節；F-280～F-319 財管部分）。

這一層只做「步驟定義＋把行員事件轉成既有工具的呼叫」：每一步都呼叫既有工具的 handler
（get_client_profile、analyze_portfolio、build_allocation、run_stress_test、write_section、check_compliance、
submit_for_review…），不複製引擎邏輯，也不改既有的對話流程（舊畫面照樣能用）。

- 步驟：1 面談目的 → 2 現況健檢 → 3 選擇方案 → 4 合規確認 → 5 建議書確認 → 6 送主管覆核。
- 決定點：每一步都要行員按「下一步」（或送出）才往下；`field`、`select`、`goto`、`back`、`answer` 不呼叫模型、
  不新增對話（鐵律 35）；`next` 只新增一則 Agent 訊息。
- 文字：建議書段落與 Agent 訊息目前用 guided_mock.py 的模板（數字全部來自工具結果）。

狀態格式「待對齊 S0」：GuidedStep／GuidedProgress／GuidedChat／GuidedState 是照變更文件第 8.1 節先定的暫時版本，
S0 的 `backend/app/guided/types.py` 合併後換掉；`public()` 輸出的就是 8.1 的欄位。
本套件不得 import app.llm（T-HN-027）；工具在函式裡才 import。
"""
from __future__ import annotations

import datetime as dt
import itertools
import threading
from dataclasses import asdict, dataclass, field
from typing import Any, Callable

from . import guided_mock as gm

MODULE = "wealth"
STEPS = (("purpose", "面談目的"), ("health", "現況健檢"), ("plan", "選擇方案"),
         ("compliance", "合規確認"), ("proposal", "建議書確認"), ("submit", "送主管覆核"))
STEP_IDS = tuple(s for s, _ in STEPS)
TEXT_BLOCKS = {"GR-OUTPUT", "R-W13", "R-W14"}       # 改文字就能修正的 BLOCK；其他 BLOCK 要換方案
REVIEWER_NAME = "林主管（虛構）"
ETA_SECONDS = 2                                      # mock 每段預計秒數（工程預設 1～2 秒）
TW = dt.timezone(dt.timedelta(hours=8))


class GuidedError(ValueError):
    """行員事件不合法（必填未完成、步驟鎖住、送出沒確認…）：API 回 status。"""

    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


# ---- 狀態（待對齊 S0：backend/app/guided/types.py） ----
@dataclass
class GuidedStep:
    id: str
    no: int
    title: str
    status: str = "locked"            # current | done | stale | locked | stopped
    summary: str = ""
    stop_reason: str | None = None
    components: list[dict] = field(default_factory=list)
    ai_did: list[str] = field(default_factory=list)
    basis: list[dict] = field(default_factory=list)
    can_next: bool = False            # 必填都完成（前端「下一步」亮起）
    stop_actions: list[dict] = field(default_factory=list)


@dataclass
class GuidedProgress:
    stage: str
    label: str
    status: str                       # done | running | pending
    activity: str
    eta_seconds: int = ETA_SECONDS
    done_at: str | None = None


@dataclass
class GuidedChat:
    id: str
    who: str                          # agent | staff
    text: str
    options: list[dict] = field(default_factory=list)
    step_id: str = ""


@dataclass
class GuidedState:
    module: str
    subject_id: str
    steps: list[GuidedStep]
    progress: list[GuidedProgress] = field(default_factory=list)
    chat: list[GuidedChat] = field(default_factory=list)
    focus: dict | None = None
    confirm: dict | None = None
    # ---- 以下是內部狀態，不給前端 ----
    current: str = "purpose"
    values: dict[str, dict] = field(default_factory=lambda: {s: {} for s in STEP_IDS})
    data: dict[str, Any] = field(default_factory=dict)          # 工具結果
    entered: set = field(default_factory=set)
    completed: set = field(default_factory=set)
    stale: set = field(default_factory=set)
    rerun: set = field(default_factory=set)
    stopped: dict = field(default_factory=dict)                 # step_id → (原因, 動作)
    did: dict = field(default_factory=lambda: {s: [] for s in STEP_IDS})
    basis: dict = field(default_factory=lambda: {s: [] for s in STEP_IDS})
    version: int = 0
    session: Any = None
    bank_store: Any = None
    actor: Any = None
    lock: threading.RLock = field(default_factory=threading.RLock)
    _seq: Any = field(default_factory=lambda: itertools.count(1))

    def step(self, sid: str) -> GuidedStep:
        return self.steps[STEP_IDS.index(sid)]

    @property
    def proposal(self):
        return getattr(self.session, "proposal", None)

    def public(self, reviewer: bool = False) -> dict:
        render(self, reviewer)
        return {"module": self.module, "subject_id": self.subject_id,
                "steps": [asdict(s) for s in self.steps], "progress": [asdict(p) for p in self.progress],
                "chat": [asdict(c) for c in self.chat], "focus": self.focus, "confirm": self.confirm}


# ---- 狀態保存（記憶體；重置就清空） ----
_STATES: dict[str, GuidedState] = {}
_LOCK = threading.Lock()


def get_state(customer_id: str) -> GuidedState | None:
    return _STATES.get(customer_id)


def reset_all() -> None:
    with _LOCK:
        _STATES.clear()


def _default_session(customer_id: str):
    from ..agent.session import Session
    import uuid
    return Session(session_id=uuid.uuid4().hex, customer_id=customer_id, workflow_id="wealth_proposal")


def start(customer_id: str, session_factory: Callable[[str], Any] | None = None, bank_store: Any = None,
          actor: Any = None) -> GuidedState:
    """選了客戶：建立新的引導狀態，先讀客戶資料（步驟 1 的 AI 先跑），第 1 步亮起。"""
    session = (session_factory or _default_session)(customer_id)
    session.actor = actor
    state = GuidedState(module=MODULE, subject_id=customer_id,
                        steps=[GuidedStep(id=s, no=i + 1, title=t) for i, (s, t) in enumerate(STEPS)],
                        session=session, bank_store=bank_store, actor=actor)
    _enter(state, "purpose")
    with _LOCK:
        _STATES[customer_id] = state
    return state


def get_or_start(customer_id: str, **kw) -> GuidedState:
    return get_state(customer_id) or start(customer_id, **kw)


# ---- 工具呼叫 ----
def _ctx(state: GuidedState):
    from ..tools.registry import ToolContext
    return ToolContext(store=state.bank_store, customer_id=state.subject_id, session=state.session)


def _now() -> str:
    return dt.datetime.now(TW).strftime("%H:%M")


def _run(state: GuidedState, tool: str, args: dict | None = None, activity: str | None = None) -> dict:
    """呼叫既有工具的 handler，進度軸記一段；工具的業務錯誤轉成 GuidedError。"""
    from ..bank.store import BankError
    from ..tools.registry import load_tools
    from .store import WealthError
    label, default_activity = gm.TOOL_LABELS.get(tool, ("處理中", "處理中"))
    try:
        result = load_tools()[tool].handler(dict(args or {}), _ctx(state))
    except (BankError, WealthError) as exc:
        raise GuidedError(str(exc)) from exc
    result.pop("_events", None)
    if tool == "search_bank_docs" and state.proposal is not None:   # 同 Agent 迴圈：搜到的段落才能引用
        for p in result.get("passages", []):
            state.proposal.citations[p["id"]] = p
    state.progress.append(GuidedProgress(stage=f"s{len(state.progress) + 1}", label=label, status="done",
                                         activity=activity or default_activity, done_at=_now()))
    return result


def _write(state: GuidedState, sid: str, first_draft: bool = False) -> dict:
    text, addresses = gm.section_text(sid, _text_data(state), first_draft=first_draft)
    return _write_text(state, sid, text, addresses)


def _write_text(state: GuidedState, sid: str, text: str, addresses: list[str] | None = None) -> dict:
    import re
    args = {"section_id": sid, "text": text, "addresses": addresses or []}
    r = _run(state, "write_section", args, activity=f"撰寫「{_section_title(sid)}」")
    if r.get("status") == "rejected":   # 數字找不到來源：改成不含數字的保守寫法（同 mock 劇本）
        args["text"] = re.sub(r"[0-9０-９][0-9,，.．%％]*", "", text)
        r = _run(state, "write_section", args, activity=f"修改「{_section_title(sid)}」")
    return r


def _section_title(sid: str) -> str:
    from .proposal import SECTIONS
    return next((t for s, t, _ in SECTIONS if s == sid), sid)


def _text_data(state: GuidedState) -> dict:
    d = state.data
    plan = _chosen_plan(state)
    return {"profile": d.get("profile"), "analysis": d.get("analysis"), "goal": _plan_goal(state, plan),
            "plan": plan, "cite": _cite(state, "KB-POL-02"), "customer_id": state.subject_id,
            "warns": d.get("warns", []), "answers": state.values["compliance"].get("answers", {})}


def _cite(state: GuidedState, prefix: str) -> str:
    for p in (state.proposal.citations if state.proposal else {}):
        if p.startswith(prefix):
            return p
    return ""


def _chosen_plan(state: GuidedState) -> dict:
    p = state.proposal
    pid = state.values["plan"].get("plan_id")
    return (p.plans.get(pid) if p and pid else None) or {}


def _plan_goal(state: GuidedState, plan: dict) -> dict:
    return state.data.get("plan_goals", {}).get(plan.get("plan_id", ""), state.data.get("goal") or {})


# ---- 進入每一步（「AI 先跑」） ----
def _enter(state: GuidedState, sid: str) -> None:
    state.progress = []
    state.did[sid] = []
    state.stopped.pop(sid, None)
    getattr(_Enter, sid)(state)
    state.entered.add(sid)
    state.rerun.discard(sid)
    state.stale.discard(sid)
    state.completed.discard(sid)
    state.current = sid


class _Enter:
    @staticmethod
    def purpose(state: GuidedState) -> None:
        prof = _run(state, "get_client_profile")
        state.data["profile"] = prof
        kyc = prof["kyc"]
        state.did["purpose"].append(f"讀取客戶資料：{prof['age']} 歲，{kyc['risk_profile']}型，KYC 到期日 {kyc['expires_on']}")
        if prof.get("kyc_expired"):
            reason = f"KYC 已於 {kyc['expires_on']} 到期，需先重做 KYC"
            state.stopped["purpose"] = (reason, [gm.opt("通知客戶重做 KYC", "notify_kyc")])
            _say(state, "purpose", *gm.msg_kyc_stop(prof["name"], kyc["expires_on"]))
            return
        goal = (prof.get("goals") or [{}])[0]
        v = state.values["purpose"]
        v.setdefault("years", goal.get("years") or kyc.get("horizon_years") or 10)
        v.setdefault("current_amount", goal.get("current_amount") or prof.get("investable_assets", 0))
        v.setdefault("monthly_withdrawal", goal.get("monthly_withdrawal") or 0)
        v.setdefault("target_amount", goal.get("target_amount") or 0)
        v.setdefault("monthly_contribution", goal.get("monthly_contribution") or 0)
        state.data["ai_filled"] = {k for k in ("years", "current_amount", "monthly_withdrawal", "target_amount",
                                               "monthly_contribution") if v.get(k)}
        if not state.chat:
            _say(state, "purpose", *gm.msg_opening(prof["name"]))

    @staticmethod
    def health(state: GuidedState) -> None:
        h = _run(state, "get_holdings")
        a = _run(state, "analyze_portfolio")
        state.data.update(holdings=h, analysis=a)
        prr, limit = a["prr"]["prr"], a["risk_limit"]
        state.did["health"] += [f"讀取持有部位：{len(h['holdings'])} 筆，合計{gm.wan(h['total_twd'])}",
                                f"現況健檢：PRR {prr}（客戶上限 RR{limit}），超出等級商品 {len(a['over_limit_products'])} 檔"]

    @staticmethod
    def plan(state: GuidedState) -> None:
        prof, a = state.data["profile"], state.data["analysis"]
        limit = a["risk_limit"]
        v1 = state.values["purpose"]
        horizon = int(v1.get("years") or 10)
        for q in ("商品適合度 風險屬性與 RR 對照 PRR", "高齡客戶 推介 RR5 商品 閉鎖期 定存到期"):
            r = _run(state, "search_bank_docs", {"query": q})
            state.basis["plan"] += [{"id": p["id"], "label": p.get("title", p["id"])} for p in r.get("passages", [])[:2]]
        sp = _run(state, "search_products", {"max_rr": limit, "max_maturity_months": horizon * 12},
                  activity=f"篩選 RR{limit} 以內的商品")
        state.did["plan"].append(f"查規定：適合度與高齡客戶規定 {len(state.basis['plan'])} 段")
        state.did["plan"].append(f"挑選商品：RR{limit} 以內、期限 {horizon} 年內共 {sp.get('count', 0)} 檔")
        funding = (["time_deposit_matured"] if any(x.get("deposit_type") == "time" for x in state.data["holdings"]["holdings"])
                   else [])
        cards, goals = [], {}
        for name, weights in gm.plan_candidates(state.subject_id, limit):
            b = _run(state, "build_allocation", {"name": name, "weights": weights, "funding_sources": funding},
                     activity=name.split("：")[0])
            st = _run(state, "run_stress_test", {"plan_id": b["plan_id"]}, activity=f"{name.split('：')[0]}：歷史與假設情境")
            goals[b["plan_id"]] = _run(state, "plan_goal", _goal_args(v1, b), activity=f"{name.split('：')[0]}：目標試算")
            worst = min((s.get("loss_pct", 0) for s in st.get("scenarios", [])), default=0)
            state.did["plan"].append(f"壓力測試：{name.split('：')[0]}最不利情境跌幅 {gm.pct(worst)}")
            cards.append(b["plan_id"])
        state.data.update(plan_goals=goals, plan_ids=cards, funding=funding)
        if state.values["plan"].get("plan_id") not in cards:
            state.values["plan"].pop("plan_id", None)
        state.data["unreachable"] = all(_achievement(goals[c]) is not None and _achievement(goals[c]) < 1 for c in cards)

    @staticmethod
    def compliance(state: GuidedState) -> None:
        p = state.proposal
        p.recommended_plan_id = state.values["plan"]["plan_id"]
        first = not any(p.sections[s].text for s in gm.DRAFT_ORDER)
        for sid in gm.DRAFT_ORDER:
            _write(state, sid, first_draft=first)
        state.did["compliance"].append("撰寫建議書初稿：第 1～6、9 段")
        max_rounds = state.data["profile"] and 3
        check = _check(state)
        rounds = 0
        while check.get("block_count") and rounds < max_rounds - 1:
            rounds += 1
            blocks = check.get("blocks", [])
            product_blocks = [b for b in blocks if b not in TEXT_BLOCKS]
            alt = _alternative_plan(state) if product_blocks else None
            if alt:
                old = _chosen_plan(state).get("name", "").split("：")[0]
                state.values["plan"]["plan_id"] = alt["plan_id"]
                p.recommended_plan_id = alt["plan_id"]
                state.did["compliance"].append(
                    f"合規檢查第 {check['round']} 輪擋下 {'、'.join(blocks)}：{old}含超出等級商品，改用{alt['name'].split('：')[0]}")
                for sid in ("s3_goal",) + gm.PLAN_SECTIONS:
                    _write(state, sid)
            else:
                state.did["compliance"].append(f"合規檢查第 {check['round']} 輪擋下 {'、'.join(blocks)}：已改寫建議書文字")
                for sid in gm.DRAFT_ORDER:
                    _write(state, sid)
            check = _check(state)
        state.data["rounds"] = rounds
        if check.get("block_count"):
            state.stopped["compliance"] = (f"修正 {rounds} 輪後仍有 BLOCK（{'、'.join(check.get('blocks', []))}），需由理專決定",
                                           [gm.opt("回到選擇方案", "goto", "plan")])
        state.data["warns"] = list(check.get("warns", []))
        answers = state.values["compliance"].setdefault("answers", {})
        for w in list(answers):
            if w not in state.data["warns"]:
                answers.pop(w)
        state.basis["compliance"] = _rule_basis(check)

    @staticmethod
    def proposal(state: GuidedState) -> None:
        p = state.proposal
        _write(state, "s7_suitability")
        plan = _chosen_plan(state)
        prof = state.data["profile"]
        worst = min((s.get("worst_value") for s in (plan.get("stress") or {}).get("scenarios", [])
                     if isinstance(s.get("worst_value"), (int, float))), default=None)
        _write_text(state, "client_summary", gm.client_summary(prof["name"], prof["kyc"]["risk_profile"], plan, worst))
        _write_text(state, "talking_points", gm.talking_points(prof["kyc"]["risk_profile"], plan.get("plan_id", ""),
                                                               state.data.get("warns", [])))
        check = _check(state)
        state.version += 1
        state.did["proposal"] += ["依補充說明更新第七段適合度說明", "撰寫客戶版摘要與面談重點",
                                  f"重新合規檢查：BLOCK {check.get('block_count', 0)}、WARN {check.get('warn_count', 0)}"]
        if check.get("block_count") or p.unaddressed_warns():
            state.stopped["proposal"] = ("重新檢查後仍有未處理的合規項目", [gm.opt("回到合規確認", "goto", "compliance")])
        state.basis["proposal"] = _rule_basis(check)

    @staticmethod
    def submit(state: GuidedState) -> None:
        from ..tools.registry import load_tools
        from ..bank.store import BankError
        try:
            state.confirm = load_tools()["submit_for_review"].describe_action({}, _ctx(state))
        except BankError as exc:
            state.confirm = None
            state.stopped["submit"] = (str(exc), [gm.opt("回到合規確認", "goto", "compliance")])


def _check(state: GuidedState) -> dict:
    return _run(state, "check_compliance", {"plan_id": state.proposal.recommended_plan_id},
                activity=f"第 {len(state.proposal.compliance_history) + 1} 輪")


def _alternative_plan(state: GuidedState) -> dict | None:
    """BLOCK 來自商品時：從步驟 3 的候選方案挑一個組合等級在上限內、且沒有超出等級商品的（取 PRR 最高者）。"""
    p, limit = state.proposal, state.data["analysis"]["risk_limit"]
    store = _wealth()
    ok = []
    for pid in state.data.get("plan_ids", []):
        plan = p.plans[pid]
        items = [i["product_id"] for i in plan.get("items", []) if i["product_id"] != "deposit"]
        if pid != p.recommended_plan_id and all(store.product(x)["rr"] <= limit for x in items):
            ok.append(plan)
    return max(ok, key=lambda x: x["prr"]["prr"], default=None)


def _rule_basis(check: dict) -> list[dict]:
    seen, out = set(), []
    for r in check.get("results", []):
        if r.get("status") == "fail":
            for b in r.get("basis") or []:
                if b not in seen:
                    seen.add(b)
                    out.append({"id": b, "label": f"{r['rule_id']} {r.get('title', '')}"})
    return out


def _wealth():
    from .store import get_wealth_store
    return get_wealth_store()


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


def _achievement(goal: dict) -> float | None:
    """達成率（程式由 plan_goal 結果換算）：提領型＝可支應年數／目標年數；累積型＝期末金額／目標金額。上限 100%。"""
    if goal.get("mode") == "withdrawal":
        if goal.get("sustainable_indefinitely"):
            return 1.0
        years = gm.dig(goal, "inputs.years", default=0) or 0
        ys = goal.get("years_sustainable")
        return None if not years or ys is None else min(1.0, ys / years)
    target = goal.get("target_amount") or gm.dig(goal, "inputs.target_amount", default=0)
    if not target or goal.get("projected_value") is None:
        return None
    return min(1.0, goal["projected_value"] / target)


# ---- 必填檢查 ----
def missing(state: GuidedState, sid: str) -> list[str]:
    v = state.values[sid]
    if sid == "purpose":
        out = [] if v.get("goal_type") in gm.GOAL_LABEL else ["面談目的"]
        if not v.get("years"):
            out.append("年限")
        if v.get("goal_type") == "retirement_income" and not v.get("monthly_withdrawal"):
            out.append("每月提領")
        if v.get("goal_type") == "education" and not v.get("target_amount"):
            out.append("目標金額")
        return out
    if sid == "health":
        return [] if v.get("focus") in dict(gm.HEALTH_FOCUS) else ["面談重點"]
    if sid == "plan":
        return [] if v.get("plan_id") in state.data.get("plan_ids", []) else ["方案"]
    if sid == "compliance":
        answers = v.get("answers", {})
        return [f"{w} 補充說明" for w in state.data.get("warns", []) if not str(answers.get(w, "")).strip()]
    if sid == "proposal":
        return [] if v.get("confirm") in dict(gm.CONFIRM_OPTIONS) else ["建議書確認"]
    return []


# ---- 事件 ----
EVENTS = ("next", "back", "goto", "field", "select", "answer", "submit", "restart", "notify_kyc",
          "import_meeting", "accept", "reject", "focus")
NO_CHAT_EVENTS = ("back", "goto", "field", "select", "answer", "focus", "import_meeting")


def handle(state: GuidedState, event: str, value: Any = None, actor: Any = None, reviewer: bool = False) -> GuidedState:
    if event not in EVENTS:
        raise GuidedError(f"不支援的事件：{event}")
    with state.lock:
        if actor is not None:
            state.actor = actor
            state.session.actor = actor
        if event == "restart":
            return restart(state)
        if event in ("accept", "reject"):
            _review(state, event, value or {}, reviewer)
            return state
        getattr(_Events, event)(state, value)
        return state


def restart(state: GuidedState) -> GuidedState:
    """清掉這個客戶的引導進度；已送出的建議書留在原本的 session（主管覆核清單不受影響）。"""
    return start(state.subject_id, bank_store=state.bank_store, actor=state.actor,
                 session_factory=state.data.get("_session_factory"))


def _editable(state: GuidedState, sid: str) -> None:
    p = state.proposal
    if p is not None and p.locked and sid in ("plan", "compliance", "proposal", "submit"):
        raise GuidedError("建議書已送出，已鎖定不能修改", 409)


def _changed(state: GuidedState, sid: str) -> None:
    """改了某一步：後面已完成的步驟變「需重新確認」，進入時重跑 AI。"""
    i = STEP_IDS.index(sid)
    for later in STEP_IDS[i + 1:]:
        if later in state.completed:
            state.stale.add(later)
        if later in state.entered:
            state.rerun.add(later)
    if sid == "proposal" or sid == "compliance":
        state.confirm = None


class _Events:
    @staticmethod
    def next(state: GuidedState, value: Any) -> None:
        sid = state.current
        if sid in state.stopped:
            raise GuidedError(f"這一步已停止：{state.stopped[sid][0]}")
        if sid == "submit":
            raise GuidedError("最後一步請用「送出主管覆核」")
        _editable(state, sid)
        need = missing(state, sid)
        if need:
            raise GuidedError("必填未完成：" + "、".join(need))
        state.completed.add(sid)
        state.stale.discard(sid)
        i = STEP_IDS.index(sid)
        target = STEP_IDS[i + 1]
        while target in state.completed and target not in state.stale and target not in state.rerun \
                and target != STEP_IDS[-1]:
            target = STEP_IDS[STEP_IDS.index(target) + 1]
        if target in state.entered and target not in state.rerun:
            state.current = target
            state.stale.discard(target)
            state.completed.discard(target)
        else:
            _enter(state, target)
        _say(state, target, *_message_for(state, target))

    @staticmethod
    def back(state: GuidedState, value: Any) -> None:
        i = STEP_IDS.index(state.current)
        if i == 0:
            raise GuidedError("已經是第一步")
        _goto(state, STEP_IDS[i - 1])

    @staticmethod
    def goto(state: GuidedState, value: Any) -> None:
        sid = value.get("step_id") if isinstance(value, dict) else value
        if sid not in STEP_IDS:
            raise GuidedError(f"沒有這一步：{sid}")
        _goto(state, sid)

    @staticmethod
    def field(state: GuidedState, value: Any) -> None:
        _set_field(state, value)

    @staticmethod
    def select(state: GuidedState, value: Any) -> None:
        _set_field(state, value)

    @staticmethod
    def answer(state: GuidedState, value: Any) -> None:
        if not isinstance(value, dict) or not value.get("rule_id"):
            raise GuidedError("answer 需要 rule_id 與 text")
        _editable(state, "compliance")
        if value["rule_id"] not in state.data.get("warns", []):
            raise GuidedError(f"{value['rule_id']} 不是這次要補充說明的項目")
        state.values["compliance"].setdefault("answers", {})[value["rule_id"]] = str(value.get("text", "")).strip()
        if "compliance" in state.completed:
            _changed(state, "compliance")

    @staticmethod
    def focus(state: GuidedState, value: Any) -> None:
        state.focus = {"step_id": state.current, "component_id": value if isinstance(value, str) else "", "field": ""}

    @staticmethod
    def import_meeting(state: GuidedState, value: Any) -> None:
        """「從面談紀錄帶入」：依 KYC 目標與上次面談紀錄預填（AI 預填的欄位淡色底）。不呼叫模型。"""
        prof = state.data.get("profile") or {}
        goal = (prof.get("goals") or [{}])[0]
        v = state.values["purpose"]
        v["goal_type"] = gm.KYC_GOAL_TO_OPTION.get(goal.get("type", ""), "growth")
        state.data.setdefault("ai_filled", set()).add("goal_type")
        if "purpose" in state.completed:
            _changed(state, "purpose")

    @staticmethod
    def notify_kyc(state: GuidedState, value: Any) -> None:
        from . import audit
        state.did["purpose"].append("已通知客戶重做 KYC（問卷由客戶自行作答，不引導作答）")
        state.data["kyc_notified"] = True
        audit.append(_actor_name(state), "notify_kyc", f"KYC-{state.subject_id}", {"customer_id": state.subject_id})

    @staticmethod
    def submit(state: GuidedState, value: Any) -> None:
        from ..tools.registry import load_tools
        from ..bank.store import BankError
        if state.current != "submit":
            raise GuidedError("請先完成前面的步驟")
        if "submit" in state.stopped:
            raise GuidedError(state.stopped["submit"][0])
        if not (isinstance(value, dict) and value.get("confirmed") is True):
            raise GuidedError("送出主管覆核需要確認（confirmed=true）")
        try:
            r = load_tools()["submit_for_review"].handler({"note": "引導式工作頁送出"}, _ctx(state))
        except BankError as exc:
            raise GuidedError(str(exc)) from exc
        r.pop("_events", None)
        state.completed.add("submit")
        state.confirm = None
        state.did["submit"].append(f"已送出主管覆核：{r['proposal_id']}")
        _say(state, "submit", *gm.msg_submitted(r["proposal_id"]))


def _goto(state: GuidedState, sid: str) -> None:
    if sid not in state.entered:
        raise GuidedError("這一步還鎖住", 400)
    state.current = sid
    state.focus = None


def _set_field(state: GuidedState, value: Any) -> None:
    """改值：不呼叫模型、不新增對話。value = {step_id?, field, value} 或 {section_id, text}（建議書直接改字）。"""
    if not isinstance(value, dict):
        raise GuidedError("field／select 需要 {field, value}")
    sid = value.get("step_id") or state.current
    if sid not in STEP_IDS or sid not in state.entered:
        raise GuidedError("這一步還鎖住")
    _editable(state, sid)
    if value.get("section_id"):
        return _edit_section(state, value["section_id"], str(value.get("text", "")))
    name, val = value.get("field"), value.get("value")
    allowed = {"purpose": {"goal_type", "years", "monthly_withdrawal", "target_amount", "current_amount",
                           "monthly_contribution"}, "health": {"focus"}, "plan": {"plan_id"},
               "proposal": {"confirm"}}.get(sid, set())
    if name not in allowed:
        raise GuidedError(f"這一步沒有欄位 {name}")
    if name == "goal_type" and val not in gm.GOAL_LABEL:
        raise GuidedError("面談目的不在選項內")
    if name == "plan_id" and val not in state.data.get("plan_ids", []):
        raise GuidedError("沒有這個方案")
    if name in {"years", "monthly_withdrawal", "target_amount", "current_amount", "monthly_contribution"}:
        try:
            val = float(val)
        except (TypeError, ValueError):
            raise GuidedError(f"{name} 要是數字") from None
        if val < 0:
            raise GuidedError(f"{name} 不能是負數")
        state.data.get("ai_filled", set()).discard(name)
    old = state.values[sid].get(name)
    state.values[sid][name] = val
    if old != val and sid in state.completed or (old != val and sid == state.current and _later_entered(state, sid)):
        _changed(state, sid)
    if name == "plan_id" and state.proposal is not None:
        state.proposal.recommended_plan_id = val


def _later_entered(state: GuidedState, sid: str) -> bool:
    return any(s in state.entered for s in STEP_IDS[STEP_IDS.index(sid) + 1:])


def _edit_section(state: GuidedState, section_id: str, text: str) -> None:
    """步驟 5 的建議書段落直接改字 → 段落檢查＋重跑合規檢查（同 PATCH /api/proposals/…/sections，純程式）。"""
    from ..tools.write_section import apply_text
    from .proposal import WRITABLE
    if state.current != "proposal":
        raise GuidedError("只有在「建議書確認」這一步能直接改字")
    if section_id not in WRITABLE:
        raise GuidedError(f"這一段不能改：{section_id}")
    p = state.proposal
    store = _wealth()
    apply_text(p, store, section_id, text, p.sections[section_id].addresses, "advisor")
    check = _check(state)
    state.version += 1
    state.values["proposal"]["edited"] = True
    if check.get("block_count") or p.unaddressed_warns():
        state.stopped["proposal"] = ("修改後的內容有合規問題，請再修改", [gm.opt("回到合規確認", "goto", "compliance")])
    else:
        state.stopped.pop("proposal", None)


def _review(state: GuidedState, event: str, value: dict, reviewer: bool) -> None:
    """主管覆核（同 POST /api/proposals/{id}/review 的規則）：核准，或退回（一定要有原因）。"""
    from . import audit
    if not reviewer:
        raise GuidedError("只有財管主管可以覆核", 403)
    p = state.proposal
    if p is None or p.status != "pending_review":
        raise GuidedError("這份建議書不是待覆核", 409)
    decision = "approve" if event == "accept" else "return"
    reason = str(value.get("reason") or value.get("comment") or "").strip()
    if decision == "return" and not reason:
        raise GuidedError("退回一定要選原因")
    name = _actor_name(state, REVIEWER_NAME)
    entry = {"decision": decision, "comment": reason, "reviewer": name, "reviewed_at": audit.now_text()}
    p.status = "approved" if decision == "approve" else "returned"
    p.review = {**p.review, **entry}
    p.review_history.append(dict(entry))
    audit.append(name, decision, p.proposal_id, {"comment": reason, "via": "guided"}, actor_id=_actor_id(state))
    p.refresh_generated(_wealth())
    if decision == "return":   # 退回後解鎖，理專從選擇方案改起
        state.completed.discard("submit")
        _changed(state, "plan")
        state.current = "submit"
    _say(state, "submit", *gm.msg_reviewed(decision, reason))


def _actor_name(state: GuidedState, fallback: str = "周理專（虛構）") -> str:
    a = state.actor
    return (a.get("name") if isinstance(a, dict) and a.get("name") else fallback)


def _actor_id(state: GuidedState) -> str | None:
    a = state.actor
    return a.get("user_id") if isinstance(a, dict) else None


# ---- Agent 訊息 ----
def _say(state: GuidedState, step_id: str, text: str, options: list[dict]) -> None:
    state.chat.append(GuidedChat(id=f"m{next(state._seq)}", who="agent", text=text, options=options, step_id=step_id))


def _message_for(state: GuidedState, sid: str) -> tuple[str, list[dict]]:
    d = state.data
    if sid == "health":
        a = d["analysis"]
        prr, limit = a["prr"]["prr"], a["risk_limit"]
        top = max((x["weight"] for x in a["concentration"].get("products_over", [])), default=None)
        return gm.msg_after_purpose(prr, limit, max(0, prr - limit), top)
    if sid == "plan":
        return gm.msg_after_health(_plan_cards(state), d.get("unreachable", False))
    if sid == "compliance":
        plan = _chosen_plan(state)
        check = state.proposal.latest_check or {}
        warns = [r for r in check.get("results", []) if r.get("status") == "fail" and r.get("severity") == "WARN"]
        return gm.msg_after_plan(_plan_label(state, plan), d.get("rounds", 0), check.get("block_count", 0), warns)
    if sid == "proposal":
        return gm.msg_after_compliance((state.proposal.latest_check or {}).get("block_count", 0), state.version)
    if sid == "submit":
        return gm.msg_after_proposal(state.version)
    return gm.msg_opening(d["profile"]["name"])


def _plan_label(state: GuidedState, plan: dict) -> str:
    rr = _max_rr(plan)
    return f"{plan.get('name', '').split('：')[0]}（最高 RR{rr}）"


def _max_rr(plan: dict) -> int:
    store = _wealth()
    return max((store.product(i["product_id"])["rr"] for i in plan.get("items", []) if i["product_id"] != "deposit"),
               default=0)


# ---- 畫面元件（第 6.5 節白名單） ----
def _plan_cards(state: GuidedState) -> list[dict]:
    p, limit = state.proposal, state.data["analysis"]["risk_limit"]
    cards = []
    for pid in state.data.get("plan_ids", []):
        plan = p.plans[pid]
        goal = state.data["plan_goals"].get(pid, {})
        ach = _achievement(goal)
        rr = _max_rr(plan)
        fields = [{"label": "預期達成率", "value": gm.pct(ach, 0) if ach is not None else "—"},
                  {"label": "歷史最大跌幅", "value": gm.pct(gm.dig(plan, "metrics.max_drawdown"))},
                  {"label": "最高 RR", "value": f"RR{rr}"},
                  {"label": "組合風險等級", "value": f"PRR {plan['prr']['prr']}"}]
        if goal.get("mode") == "withdrawal" and goal.get("years_sustainable") is not None:
            fields.insert(1, {"label": "可支應年數", "value": f"{goal['years_sustainable']:.1f} 年"})
        details = [{"label": sc["name"], "value": f"{gm.pct(sc.get('loss_pct'))}（100 萬元最低剩 "
                                                   f"{gm.wan(sc['worst_value'])}）"}
                   for sc in (plan.get("stress") or {}).get("scenarios", [])]
        cards.append({"id": pid, "title": plan["name"], "fields": fields, "details": details,
                      "items": [{"label": f"{i.get('name', i['product_id'])}", "value": f"{i['weight'] * 100:.0f}%"}
                                for i in plan.get("items", [])],
                      "flag": "含超出客戶風險屬性上限的商品" if rr > limit else "",
                      "selected": state.values["plan"].get("plan_id") == pid})
    return cards


def _components(state: GuidedState, sid: str, reviewer: bool) -> list[dict]:
    d, v = state.data, state.values[sid]
    if sid not in state.entered or "profile" not in d or sid in state.stopped and sid == "purpose":
        return []
    if sid == "purpose":
        filled = d.get("ai_filled", set())
        g = v.get("goal_type")
        fields = [{"name": "goal_type", "label": "目標類型", "type": "choice", "value": g, "required": True,
                   "ai_filled": "goal_type" in filled,
                   "options": [{"value": val, "label": label} for val, label, _ in gm.GOAL_OPTIONS]}]
        if g in (None, "retirement_income"):
            fields.append({"name": "monthly_withdrawal", "label": "每月提領（元）", "type": "number",
                           "value": v.get("monthly_withdrawal"), "required": g == "retirement_income",
                           "ai_filled": "monthly_withdrawal" in filled})
        if g in ("education", "growth", "deposit_reallocation"):
            fields.append({"name": "target_amount", "label": "目標金額（元）", "type": "number",
                           "value": v.get("target_amount"), "required": g == "education",
                           "ai_filled": "target_amount" in filled})
            fields.append({"name": "monthly_contribution", "label": "每月投入（元）", "type": "number",
                           "value": v.get("monthly_contribution"), "required": False,
                           "ai_filled": "monthly_contribution" in filled})
        fields += [{"name": "years", "label": "年限（年）", "type": "number", "value": v.get("years"), "required": True,
                    "ai_filled": "years" in filled},
                   {"name": "current_amount", "label": "可投入金額（元）", "type": "number",
                    "value": v.get("current_amount"), "required": False, "ai_filled": "current_amount" in filled}]
        return [{"id": "purpose_form", "type": "form", "title": "面談目的", "fields": fields,
                 "actions": [{"label": "從面談紀錄帶入", "event": "import_meeting"}],
                 "note": (d["profile"].get("last_meeting_note") or "")}]
    if sid == "health" and "analysis" in d:
        a = d["analysis"]
        prr, limit = a["prr"]["prr"], a["risk_limit"]
        conc = a["concentration"]
        top = max((x["weight"] for x in conc.get("products_over", [])), default=None)
        dep = a["deposits"]
        lights = [
            {"label": "風險等級", "level": "yellow" if a.get("prr_exceeds_limit") else "green",
             "text": f"PRR {prr}，客戶上限 RR{limit}" + (f"，超出 {prr - limit} 級" if prr > limit else "")},
            {"label": "單一商品集中度", "level": "yellow" if conc.get("products_over") else "green",
             "text": (f"{'、'.join(x['key'] for x in conc['products_over'])} 占 {gm.pct(top, 0)}，上限 "
                      f"{gm.pct(conc['single_product_max'], 0)}") if top else "沒有超過上限"},
            {"label": "流動性", "level": "green" if dep.get("enough") else "yellow",
             "text": f"存款可支應 {dep.get('months_of_expense')} 個月支出（建議 {dep.get('required_months')} 個月）"
                     + "".join(f"；定存 {t['maturity_date']} 到期" for t in dep.get("time_deposits", []))},
            {"label": "費用", "level": "green",
             "text": f"年費用 NT${a['annual_fees']['total_twd']:,}（{gm.pct(a['annual_fees']['pct_of_total'])}）"},
        ]
        if v.get("focus") == "flags":
            for x in lights:
                x["in_focus"] = x["level"] != "green"
        alloc = [{"label": x["key"], "value": gm.pct(x["weight"], 0)} for x in a["allocation"]["asset_class"]]
        return [{"id": "health_lights", "type": "lights", "title": "現況健檢", "items": lights},
                {"id": "health_calc", "type": "calc_card", "title": "資產概況",
                 "items": [{"label": "可投資資產", "value": gm.wan(d["profile"]["investable_assets"])},
                           {"label": "目前持有合計", "value": gm.wan(a["total_amount_twd"])}] + alloc},
                {"id": "focus", "type": "choice", "title": "健檢結果是否列為面談重點", "field": "focus",
                 "value": v.get("focus"), "options": [{"value": a_, "label": b} for a_, b in gm.HEALTH_FOCUS]}]
    if sid == "plan" and d.get("plan_ids"):
        return [{"id": "plan_cards", "type": "cards", "title": "選擇方案", "field": "plan_id",
                 "value": v.get("plan_id"), "items": _plan_cards(state)}]
    if sid == "compliance" and state.proposal and state.proposal.latest_check:
        check = state.proposal.latest_check
        lights = [{"label": f"{r['rule_id']} {r.get('title', '')}".strip(),
                   "level": ("red" if r.get("severity") == "BLOCK" else "yellow") if r.get("status") == "fail" else "green",
                   "text": r.get("message", "")} for r in check.get("results", [])]
        lights.sort(key=lambda x: {"red": 0, "yellow": 1, "green": 2}[x["level"]])
        comps = [{"id": "compliance_lights", "type": "lights", "title": "合規檢查結果", "items": lights}]
        answers = v.get("answers", {})
        by_id = {r["rule_id"]: r for r in check.get("results", [])}
        for w in d.get("warns", []):
            r = by_id.get(w, {})
            comps.append({"id": f"qa_{w}", "type": "qa", "rule_id": w,
                          "question": f"「{r.get('title', w)}」需補充說明",
                          "options": [gm.warn_note(w), gm.CUSTOM], "value": answers.get(w, "")})
        return comps
    if sid == "proposal" and state.proposal is not None and "proposal" in state.entered:
        p = state.proposal
        p.refresh_generated(_wealth())
        main = [s for s in p.sections.values() if s.sid not in ("client_summary", "talking_points")]
        extra = [s for s in p.sections.values() if s.sid in ("client_summary", "talking_points")]
        return [{"id": "proposal_doc", "type": "doc_preview", "title": f"投資建議書 v{state.version}",
                 "sections": [{"id": s.sid, "title": s.title, "text": s.text, "editable": s.writable and not p.locked}
                              for s in main],
                 "collapsed": [{"id": s.sid, "title": s.title, "text": s.text} for s in extra]},
                {"id": "confirm", "type": "choice", "title": "建議書是否確認", "field": "confirm",
                 "value": v.get("confirm"), "options": [{"value": a_, "label": b} for a_, b in gm.CONFIRM_OPTIONS]}]
    if sid == "submit":
        p = state.proposal
        if reviewer and p is not None and p.status == "pending_review":
            return [{"id": "review", "type": "choice", "title": "覆核",
                     "options": [{"value": "accept", "label": "核准"}, {"value": "reject", "label": "退回"}],
                     "reasons": list(gm.RETURN_REASONS)}]
        if p is not None and p.status != "draft":
            return [{"id": "submit_status", "type": "calc_card", "title": "送出狀態",
                     "items": [{"label": "文件編號", "value": p.proposal_id},
                               {"label": "狀態", "value": p.public()["status_label"]}]
                              + ([{"label": "主管意見", "value": p.review.get("comment", "")}]
                                 if p.review.get("comment") else [])}]
    return []


def _summary(state: GuidedState, sid: str) -> str:
    d, v = state.data, state.values[sid]
    if sid == "purpose" and v.get("goal_type"):
        return gm.summary_purpose(v)
    if sid == "health" and "analysis" in d:
        a = d["analysis"]
        over = max(0, a["prr"]["prr"] - a["risk_limit"])
        top = max((x["weight"] for x in a["concentration"].get("products_over", [])), default=None)
        parts = ([f"風險超標 {over} 級"] if over else []) + ([f"集中度 {gm.pct(top, 0)}"] if top else [])
        return "・".join(parts) or "無超標項目"
    if sid == "plan" and v.get("plan_id") and state.proposal:
        plan = _chosen_plan(state)
        ach = _achievement(d["plan_goals"].get(plan.get("plan_id"), {}))
        return (f"{plan['name'].split('：')[0]}・RR{_max_rr(plan)}"
                + (f"・達成率 {gm.pct(ach, 0)}" if ach is not None else ""))[:30]
    if sid == "compliance" and state.proposal and state.proposal.latest_check:
        c = state.proposal.latest_check
        n = len(d.get("warns", []))
        return f"BLOCK {c.get('block_count', 0)}・WARN {n} 已說明" if n else f"BLOCK {c.get('block_count', 0)}・WARN 0"
    if sid == "proposal" and state.version:
        return f"建議書 v{state.version} 已確認"
    if sid == "submit" and state.proposal is not None and state.proposal.status != "draft":
        return state.proposal.public()["status_label"]
    return ""


def render(state: GuidedState, reviewer: bool = False) -> None:
    """依內部狀態重算每一步的狀態、元件、摘要（每次輸出前呼叫；不呼叫任何工具或模型）。"""
    p = state.proposal
    review_mode = reviewer and p is not None and p.status == "pending_review"
    for s in state.steps:
        sid = s.id
        if review_mode:
            s.status = "current" if sid == "submit" else "done"
        elif sid in state.stopped and sid == state.current:
            s.status = "stopped"
        elif sid == state.current:
            s.status = "current"
        elif sid in state.stale:
            s.status = "stale"
        elif sid in state.completed:
            s.status = "done"
        else:
            s.status = "locked"
        reason = state.stopped.get(sid)
        s.stop_reason, s.stop_actions = (reason[0], reason[1]) if reason else (None, [])
        s.components = _components(state, sid, reviewer) if sid in state.entered else []
        s.ai_did = list(state.did.get(sid, []))
        s.basis = list(state.basis.get(sid, []))
        s.summary = _summary(state, sid) if sid in state.completed or review_mode else ""
        s.can_next = sid in state.entered and sid not in state.stopped and sid != "submit" and not missing(state, sid)
