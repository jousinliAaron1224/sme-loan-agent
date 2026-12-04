"""流程 D 的 API（F-130、F-136～F-141，變更文件 16.7）。活動狀態的正本在 marketing/store（D1），回應以
Campaign.public()／summary()／LeadTask.public() 為主（欄位名跟 frontend/src/marketing/types.ts 一致），D2 另外加欄位。
權限在後端檢查（鐵律 17）：行銷 API 用 MARKETING_ROLES；核准企劃、派發名單的確認只給 MARKETING_APPROVE_ROLES；
行銷任務給理專（自己的）與管理員。

主代理合併時要接（main.py、home.py 不在 D2 的範圍）：
- main.py：`app.include_router(marketing_router)`；`/api/reset` 呼叫 `api_marketing.reset()`；
  `POST /api/actions/{action_id}` 在 loop.resume 之前呼叫 `api_marketing.check_action_role(session, action_id, approve, user)`。
- home.py：海報 `opportunities`、`campaigns_running`、`plan_pending` 用 `home_posters(user)[key]`；理專「我的待辦」加 `advisor_todos(user)`。
- 流程 B 客戶清單的活動標籤：`campaign_tags(customer_ids, advisor_id)`（或前端直接讀 GET /api/marketing/tasks）。
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from .auth.deps import api_error, ensure_workflow, require_roles, role_name
from .auth.roles import MARKETING_APPROVE_ROLES, MARKETING_ROLES
from .bank.store import BankError
from .tools import marketing_workbench as mw

router = APIRouter(prefix="/api/marketing")
MK = [Depends(require_roles(*MARKETING_ROLES))]
APPROVE_TOOLS = ("submit_plan_for_approval", "dispatch_leads")
DEFAULT_RUN_MESSAGE = "幫我產生 {cid} 的企劃"
CODE_STATUS = {"not_found": 404, "forbidden_add_back": 409, "reason_required": 400, "blocked": 409, "invalid": 400}


def _sessions():
    from .main import sessions
    return sessions


def _err(exc: BankError, default: int = 400) -> HTTPException:
    return HTTPException(CODE_STATUS.get(getattr(exc, "code", ""), default), str(exc))


def _camp(campaign_id: str):
    try:
        return mw.campaign(campaign_id)
    except BankError as exc:
        raise _err(exc, 404)


def _campaign_session(request: Request, campaign_id: str):
    """一個活動一個 session（按鈕、問 AI、確認卡都用它；存在 Campaign.session_id）；重置後舊 session 不在就重建。"""
    camp = _camp(campaign_id)
    s = _sessions().get(camp.session_id) if camp.session_id else None
    if s is None or s.workflow_id != mw.WORKFLOW_ID:
        ensure_workflow(request, mw.WORKFLOW_ID)
        s = _sessions().create(campaign_id, mw.WORKFLOW_ID)
        camp.session_id = s.session_id
    s.actor = getattr(request.state, "user", None)
    return s


def _stream(session, campaign_id: str, make):
    """NDJSON（同 /api/chat）：第一行 {"type":"session"}；整輪完成且文案都通過時補 campaign_progress 第 7 步。"""
    from . import main

    def events():
        yield {"type": "session", "session_id": session.session_id, "campaign_id": campaign_id}
        for e in make():
            if e.get("type") == "done" and e.get("status") == "completed" and mw.extra(campaign_id).progress.get(6):
                yield mw.mark_step(_camp(campaign_id), 7)
            yield e
    return main._stream(session, events)


def check_action_role(session, action_id: str, approve: bool = True, user: dict | None = None) -> None:
    """給 main.py 的 POST /api/actions/{action_id}：核准企劃、派發名單只有行銷主管（或管理員）能按確認 → 否則 403。"""
    if not approve or session is None:
        return
    action = session.pending_action(action_id)
    if action is None or action.tool not in APPROVE_TOOLS:
        return
    role = (user or getattr(session, "actor", None) or {}).get("role", "")
    if role not in MARKETING_APPROVE_ROLES:
        what = "核准企劃" if action.tool == "submit_plan_for_approval" else "派發名單"
        raise api_error(403, "forbidden", f"{what}需要「{role_name('marketing_head')}」角色。")


def reset() -> None:
    mw.reset()


# ---------------------------------------------------------------- 活動
@router.get("/campaigns", dependencies=MK)
def campaigns() -> list[dict]:
    """Campaign.summary()＋compliance_text。"""
    return [mw.summary_row(c) for c in mw.ms().campaigns()]


class CampaignIn(BaseModel):
    title: str
    purpose: str = "reallocate"
    product_ids: list[str] = []
    budget: int = 0
    period_start: str = ""
    period_end: str = ""
    channels: list[str] | None = None
    tag: str = ""
    opportunity_id: str | None = None
    conditions: list[dict] | None = None


@router.post("/campaigns", dependencies=MK)
def create_campaign(body: CampaignIn, request: Request) -> dict:
    """新活動；給 opportunity_id 沒給 conditions 時帶入商機卡的條件（「用這個」）。"""
    if not body.title.strip():
        raise HTTPException(400, "活動名稱不能是空的")
    conds = body.conditions
    if body.opportunity_id and not conds:
        op = next((o for o in mw.opportunities() if o.get("op_id") == body.opportunity_id), None)
        conds = (op or {}).get("conditions") or None
    user = getattr(request.state, "user", None) or {}
    try:
        camp = mw.call(mw.ms().create_campaign, body.title.strip(), purpose=body.purpose, product_ids=body.product_ids,
                       budget=body.budget, period_start=body.period_start, period_end=body.period_end,
                       channels=body.channels, tag=body.tag, owner=user.get("user_id", ""),
                       opportunity_id=body.opportunity_id, conditions=conds)
    except BankError as exc:
        raise _err(exc)
    return mw.campaign_public(camp.campaign_id)


@router.get("/campaigns/{campaign_id}", dependencies=MK)
def campaign(campaign_id: str) -> dict:
    _camp(campaign_id)
    return mw.campaign_public(campaign_id)


class CampaignPatch(BaseModel):
    name: str | None = None          # 前端舊欄位名；同 title
    title: str | None = None
    product_id: str | None = None    # 單一商品（前端下拉）；同 product_ids=[product_id]
    product_ids: list[str] | None = None
    objective: str | None = None     # 同 purpose（代碼 reallocate…或中文標籤都收）
    purpose: str | None = None
    budget: int | None = None
    period_start: str | None = None
    period_end: str | None = None


@router.patch("/campaigns/{campaign_id}", dependencies=MK)
def patch_campaign(campaign_id: str, body: CampaignPatch) -> dict:
    """改目標（名稱、商品、目的、預算、期間）；商品改了而且已有客群 → 程式重算漏斗與預估（R-MK02 看商品 RR）。"""
    from .marketing.types import PURPOSE_LABEL, PURPOSES
    camp = _camp(campaign_id)
    _editable(camp)
    title = body.title if body.title is not None else body.name
    if title is not None:
        if not title.strip():
            raise HTTPException(400, "活動名稱不能是空的")
        camp.title = title.strip()
    pids = body.product_ids if body.product_ids is not None else ([body.product_id] if body.product_id else
                                                                 ([] if body.product_id == "" else None))
    changed = False
    if pids is not None:
        for pid in pids:
            if not mw.product(pid):
                raise HTTPException(400, f"貨架上沒有這個商品：{pid}")
        changed = list(pids) != list(camp.product_ids)
        camp.product_ids = list(pids)
    purpose = body.purpose if body.purpose is not None else body.objective
    if purpose is not None:
        code = purpose if purpose in PURPOSES else next((k for k, v in PURPOSE_LABEL.items() if v == purpose), None)
        if code is None:
            raise HTTPException(400, f"活動目的要是 {'、'.join(PURPOSE_LABEL.values())} 之一")
        camp.purpose = code
    if body.budget is not None:
        if body.budget < 0:
            raise HTTPException(400, "預算不能是負數")
        camp.budget = int(body.budget)
        changed = True
    for k in ("period_start", "period_end"):
        if getattr(body, k) is not None:
            setattr(camp, k, getattr(body, k))
    if changed and camp.segment.conditions:
        try:
            mw.call(mw.ms().recompute, campaign_id)
        except BankError as exc:
            raise _err(exc)
    return mw.campaign_public(campaign_id)


@router.get("/products", dependencies=MK)
def products() -> list[dict]:
    """商品下拉：貨架商品 {product_id, name, rr}。"""
    return [{"product_id": p.get("product_id"), "name": p.get("name"), "rr": p.get("rr")} for p in mw.ms().products()]


class RunIn(BaseModel):
    message: str | None = None


@router.post("/campaigns/{campaign_id}/run", dependencies=MK)
def run(campaign_id: str, request: Request, body: RunIn | None = None):
    """按鈕（AI 產生企劃／送法遵檢核／送主管核准／派發名單）都走這裡：message 不給＝產生企劃。"""
    from . import main
    from .agent import loop
    session = _campaign_session(request, campaign_id)
    message = ((body.message if body else None) or DEFAULT_RUN_MESSAGE.format(cid=campaign_id)).strip()
    return _stream(session, campaign_id, lambda: loop.run_turn(main.store, session, message))


class ActionIn(BaseModel):
    approve: bool
    edits: dict | None = None


@router.post("/campaigns/{campaign_id}/actions/{action_id}", dependencies=MK)
def decide(campaign_id: str, action_id: str, body: ActionIn, request: Request):
    """確認卡（同 /api/actions，不用帶 session_id）：核准企劃、派發名單只有行銷主管能確認（T-HN-102）。"""
    from . import main
    from .agent import loop
    camp = _camp(campaign_id)
    session = _sessions().get(camp.session_id) if camp.session_id else None
    if session is None or session.pending_action(action_id) is None:
        raise HTTPException(404, "這個動作已經處理過或不存在")
    user = getattr(request.state, "user", None)
    check_action_role(session, action_id, body.approve, user)
    session.actor = user
    return _stream(session, campaign_id, lambda: loop.resume(main.store, session, action_id, body.approve, body.edits))


def _editable(camp) -> None:
    if camp.status in ("dispatched", "closed"):
        raise HTTPException(409, "名單已派發，活動已鎖定")
    s = _sessions().get(camp.session_id) if camp.session_id else None
    if s is not None and s.lock.locked():
        raise HTTPException(409, "Agent 正在處理這個活動，請稍後再改")


class SegmentIn(BaseModel):
    conditions: list[dict]


@router.patch("/campaigns/{campaign_id}/segment", dependencies=MK)
def patch_segment(campaign_id: str, body: SegmentIn) -> dict:
    """改條件 → 程式重算客群、漏斗、預估（F-133～F-135）；回活動全部內容。"""
    _editable(_camp(campaign_id))
    try:
        mw.call(mw.ms().set_segment, campaign_id, body.conditions)
    except BankError as exc:
        raise _err(exc)
    return mw.campaign_public(campaign_id)


class CopyIn(BaseModel):
    text: str


@router.patch("/campaigns/{campaign_id}/copies/{channel}", dependencies=MK)
def patch_copy(campaign_id: str, channel: str, body: CopyIn, request: Request) -> dict:
    """行銷人員改文案 → 重新預檢（有 BLOCK 也存，畫面顯示結果；送法遵時會擋）。回 {copy, campaign}。"""
    from .auth.deps import request_actor
    from .wealth import audit
    camp = _camp(campaign_id)
    _editable(camp)
    if channel not in camp.channels:
        raise HTTPException(404, f"這個活動沒有這個通路：{channel}")
    if not body.text.strip():
        raise HTTPException(400, "文案不能是空的")
    if (camp.compliance or {}).get("status") == "reviewing":
        raise HTTPException(409, "文案已送法遵審查中，不能改")
    copy = mw.save_copy(camp, channel, body.text.strip(), "human")
    name, uid = request_actor(request, "行銷企劃")
    audit.append(name, "edit_copy", campaign_id, {"channel": channel, "passed": copy.passed}, actor_id=uid)
    return {"copy": copy.public(), "campaign": mw.campaign_public(campaign_id)}


class AddBackIn(BaseModel):
    reason: str = ""


@router.post("/campaigns/{campaign_id}/audience/{customer_id}", dependencies=MK)
def add_back(campaign_id: str, customer_id: str, body: AddBackIn, request: Request) -> dict:
    """手動加回（鐵律 23）：R-MK01～03 剔除的 → 409；沒寫理由 → 400；不在排除清單 → 400。加回後程式重算。"""
    from .auth.deps import request_actor
    from .wealth import audit
    _editable(_camp(campaign_id))
    try:
        mw.call(mw.ms().add_back, campaign_id, customer_id, body.reason)
    except BankError as exc:
        raise _err(exc)
    name, uid = request_actor(request, "行銷企劃")
    audit.append(name, "add_back", campaign_id, {"customer_id": customer_id, "reason": body.reason.strip()}, actor_id=uid)
    return mw.campaign_public(campaign_id)


@router.get("/opportunities", dependencies=MK)
def opportunities() -> list[dict]:
    return mw.opportunities()


# ---------------------------------------------------------------- 理專的行銷任務（F-141）
def _task_user(request: Request) -> dict:
    user = getattr(request.state, "user", None) or {}
    if user.get("role") not in ("advisor", "admin"):
        raise api_error(403, "forbidden", "行銷任務只給「理專」（自己的）與管理員。")
    return user


@router.get("/tasks")
def tasks(request: Request, campaign_id: str | None = None) -> list[dict]:
    """LeadTask.public() 的清單；理專只看自己的。"""
    user = _task_user(request)
    adv = user.get("user_id") if user.get("role") == "advisor" else None
    return [t.public() for t in mw.ms().tasks(adv, campaign_id)]


class TaskIn(BaseModel):
    status: str                 # todo／contacted／interested／not_needed
    opt_out: bool = False       # 客戶表示拒絕行銷（寫回客戶資料，之後所有活動 R-MK01 剔除）
    note: str = ""


@router.patch("/tasks/{task_id}")
def patch_task(task_id: str, body: TaskIn, request: Request) -> dict:
    from .auth.deps import request_actor
    from .wealth import audit
    user = _task_user(request)
    try:
        t = mw.call(mw.ms().task, task_id)
    except BankError as exc:
        raise _err(exc, 404)
    if user.get("role") == "advisor" and t.advisor_id != user.get("user_id"):
        raise api_error(403, "forbidden", "只能標記自己的行銷任務。")
    name, uid = request_actor(request, "理專")
    try:
        t = mw.call(mw.ms().mark_task, task_id, body.status, opt_out=body.opt_out, note=body.note.strip(), by=name)
    except BankError as exc:
        raise _err(exc)
    audit.append(name, "mark_task", t.campaign_id, {"task_id": task_id, "status": body.status,
                                                    "opt_out": body.opt_out}, actor_id=uid)
    return t.public()


# ---------------------------------------------------------------- 給 home.py 與流程 B（主代理接）
def campaign_tags(customer_ids=None, advisor_id: str | None = None) -> dict[str, list[dict]]:
    """B 客戶清單的活動標籤：{customer_id: [{campaign_id, tag, task_id, status}]}；給 advisor_id 只看他的任務。"""
    ids = list(customer_ids) if customer_ids is not None else None
    tags = mw.ms().customer_tags(ids)
    if not advisor_id:
        return tags
    mine = {t.task_id for t in mw.ms().tasks(advisor_id)}
    out = {cid: [x for x in rows if x["task_id"] in mine] for cid, rows in tags.items()}
    return {cid: rows for cid, rows in out.items() if rows}


def advisor_todos(user: dict) -> list[dict]:
    """理專首頁「我的待辦」：行銷任務：N 位客戶待聯繫（每個活動一筆）。"""
    if user.get("role") not in ("advisor", "admin"):
        return []
    adv = user.get("user_id") if user.get("role") == "advisor" else None
    by: dict[str, dict] = {}
    for t in mw.ms().tasks(adv):
        if t.status != "todo":
            continue
        d = by.setdefault(t.campaign_id, {"n": 0, "tag": t.tag, "title": t.campaign_title, "due": t.due})
        d["n"] += 1
    return [{"title": f"行銷任務：{d['n']} 位客戶待聯繫",
             "sub": f"{cid} {d['title']}・{d['tag']}" + (f"・期限 {d['due']}" if d["due"] else ""),
             "link": f"#/wealth?campaign={cid}"} for cid, d in by.items()]


def _mk_link(**params: str) -> str:
    """海報連結：#/marketing?campaign=MK-001 或 #/marketing?op=OP-01（前端 D3 的約定）。"""
    q = "&".join(f"{k}={v}" for k, v in params.items() if v)
    return "#/marketing" + (f"?{q}" if q else "")


def home_posters(user: dict) -> dict[str, dict]:
    """首頁海報（鐵律 19：只用程式算、不呼叫模型；某張出錯就不給，home.py 用替代海報）。
    回 {"opportunities", "campaigns_running", "plan_pending"}，形狀同 home._poster。"""
    from .home import _bar, _poster
    from .marketing.types import STATUS_LABEL
    as_of = mw.as_of()
    out: dict[str, dict] = {}
    try:
        ops = sorted(mw.opportunities(), key=lambda o: -int(o.get("count") or 0))
        bars = [_bar(str(o.get("title", ""))[:10], int(o.get("count") or 0), f"{int(o.get('count') or 0)} 位") for o in ops[:4]]
        top = ops[0] if ops else {}
        out["opportunities"] = _poster(
            "opportunities", "AI 建議商機", f"{top['count']} 位客戶：{top['title']}" if top else "目前沒有商機",
            str(top.get("reason", "")), as_of, int(top.get("count") or 0), "位", "最大的商機", bars,
            _mk_link(op=str(top.get("op_id", ""))))
    except Exception:
        pass
    try:
        camps = mw.ms().campaigns()
        running = [c for c in camps if c.status != "closed"]
        bars = [_bar(label, sum(1 for c in camps if c.status == k), f"{sum(1 for c in camps if c.status == k)} 檔")
                for k, label in STATUS_LABEL.items() if k != "closed"]
        dispatched = [c for c in camps if c.status == "dispatched"]
        prog = [c.dispatch.get("progress") or {} for c in dispatched]
        total = sum(int(c.dispatch.get("task_count") or 0) for c in dispatched)
        done = sum(sum(int(v) for k, v in p.items() if k != "todo") for p in prog)
        desc = f"已派發 {len(dispatched)} 檔，理專已聯繫 {done}／{total} 位。" if dispatched else "還沒有派發的活動。"
        out["campaigns_running"] = _poster("campaigns_running", "進行中活動", f"{len(running)} 檔活動進行中", desc, as_of,
                                           len(running), "檔", "進行中的活動", bars, _mk_link())
        pend = [c for c in camps if c.status in ("compliance", "approval") and (c.approval or {}).get("status") != "approved"]
        first = pend[0] if pend else None
        out["plan_pending"] = _poster(
            "plan_pending", "待核准", f"{first.campaign_id} {first.title}等你核准" if first else "目前沒有待核准的企劃",
            f"法遵：{mw.compliance_text(first)}，名單 {first.funnel.final if first.funnel else 0} 位。" if first else "",
            as_of, len(pend), "檔", "待主管核准的企劃", [_bar("待核准", len(pend), f"{len(pend)} 檔")],
            _mk_link(campaign=first.campaign_id if first else ""))
    except Exception:
        pass
    return out
