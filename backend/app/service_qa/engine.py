"""品檢的動作（工具與 API 共用）：程式檢核、情緒、AI 發現驗證、分數與風險、輔導卡、轉法遵、批次摘要。

分數與風險每次都由程式重算（recompute）；AI 只能經 add_finding 提出附原句與時間點的發現（鐵律 27）。
"""
from __future__ import annotations

from types import SimpleNamespace
from typing import Any

from .masking import mask_obj, mask_text
from .rules import (QAError, apply_findings, compute_risk, compute_score, run_scorecard, verify_quote)
from .store import ServiceQAStore, get_store
from .types import (CATEGORY_LABEL, QA_CATEGORIES, RISK_LABEL, CallQA, CoachingCard, CoachingItem, Escalation,
                    QAFinding, Sentiment, mmss)


def _now() -> str:
    from ..wealth.audit import now_text
    return now_text()


def _st(store: ServiceQAStore | None) -> ServiceQAStore:
    return store or get_store()


# ---------------------------------------------------------------- 程式檢核、情緒、分數
def program_rules(call_id: str, store: ServiceQAStore | None = None):
    st = _st(store)
    c = st.call(call_id)
    return run_scorecard(st.raw_segments(c.call_id), st.roles(c.call_id), st.meta(c.call_id), st.scorecard,
                         st.policy, st.banned_phrases)


def run_rules(call_id: str, store: ServiceQAStore | None = None) -> CallQA:
    st = _st(store)
    with st.lock:
        c = st.call(call_id)
        c.rules = program_rules(c.call_id, st)
        recompute(c.call_id, st)
        return c


def _points(st: ServiceQAStore, call_id: str, items: list[dict]) -> list[dict]:
    segs = st.raw_segments(call_id)
    roles = st.roles(call_id)
    out = []
    for it in items:
        i = int(it["index"])
        if i >= len(segs) or roles.get(segs[i]["speaker"]) != "客戶":
            continue  # 只標客戶的發言
        scores = it.get("scores") or {}
        label = it.get("sentiment") or "NEUTRAL"
        out.append({"seg_id": i, "start": float(segs[i]["start"]), "label": label,
                    "negative": float(scores.get("Negative", 0.0)), "is_negative": label == "NEGATIVE",
                    "value": round(float(scores.get("Positive", 0.0)) - float(scores.get("Negative", 0.0)), 2)})
    return out


def compute_sentiment(call_id: str, store: ServiceQAStore | None = None) -> Sentiment:
    """F-194：沿用 F-37 Comprehend。mock（或 aws 失敗）用 data/service_qa/sentiment/ 的 fixture；送出去的文字先遮罩。"""
    st = _st(store)
    c = st.call(call_id)
    fx = st.sentiment_fixture(c.call_id)
    senti = Sentiment(service="Comprehend", mode="mock", points=_points(st, c.call_id, fx))
    try:
        from ..cloud import get_cloud
        cloud = get_cloud()
        if cloud.sentiment.mode == "aws":
            customer = next((k for k, v in st.roles(c.call_id).items() if v == "客戶"), None)
            res = cloud.sentiment.detect(st.masked_dicts(c.call_id), customer)
            if res.get("fallback"):
                senti = Sentiment(service="Comprehend", mode="aws", points=_points(st, c.call_id, fx),
                                  fallback=str(res.get("fallback")))
            else:
                senti = Sentiment(service="Comprehend", mode="aws", points=_points(st, c.call_id, res.get("items", [])))
    except Exception as exc:  # demo 穩定優先：拿不到就用 fixture
        senti.fallback = f"Comprehend 失敗，改用示範結果：{type(exc).__name__}"
    with st.lock:
        c.sentiment = senti
        recompute(c.call_id, st)
    return senti


def recompute(call_id: str, store: ServiceQAStore | None = None) -> CallQA:
    """分數＝評分表權重加總；風險＝負面段數＋投訴詞＋AI 判讀未解決。全部程式算。"""
    st = _st(store)
    c = st.call(call_id)
    if not c.rules:
        return c
    apply_findings(c.rules, c.findings)
    c.score = compute_score(c.rules)
    c.risk = compute_risk(st.raw_segments(c.call_id), st.roles(c.call_id),
                          c.sentiment.points if c.sentiment else [], c.findings, st.policy)
    return c


def reset_call(call_id: str, store: ServiceQAStore | None = None) -> CallQA:
    """重新品檢這一通：清掉結果；已送出的輔導卡與轉法遵紀錄保留。"""
    st = _st(store)
    with st.lock:
        c = st.call(call_id)
        keep_coaching = c.coaching if (c.coaching and c.coaching.status == "sent") else None
        c.rules, c.findings, c.unverified, c.sentiment, c.risk, c.score = [], [], [], None, None, None
        c.coaching, c.status, c.scored_at = keep_coaching, "pending", ""
        return c


def finish(call_id: str, store: ServiceQAStore | None = None) -> CallQA:
    """批次每通結束：AI 沒跑到的程式步驟補跑，再算分數與風險。"""
    st = _st(store)
    c = st.call(call_id)
    if not c.rules:
        run_rules(c.call_id, st)
    if c.sentiment is None:
        compute_sentiment(c.call_id, st)
    with st.lock:
        recompute(c.call_id, st)
        c.status, c.scored_at = "scored", _now()
    return c


# ---------------------------------------------------------------- AI 發現（F-193）
def add_finding(call_id: str, category: str, quote: str, time: Any, message: str,
                store: ServiceQAStore | None = None) -> QAFinding:
    """原句不在（遮罩後的）逐字稿或時間點對不上 → 記進 unverified 並丟 QAError（T-HN-122）。"""
    st = _st(store)
    c = st.call(call_id)
    category = category if category in QA_CATEGORIES else "other"
    quote, message = mask_text(str(quote or "")).strip(), mask_text(str(message or "")).strip()
    segs = st.masked_dicts(c.call_id)
    try:
        if not message:
            raise QAError("要寫一句具體的說明（對事不對人）")
        i = verify_quote(segs, quote, time)
    except QAError as exc:
        with st.lock:
            c.unverified.append({"quote": quote, "message": message, "error": str(exc), "category": category,
                                 "time": str(time or "")})
        raise
    roles = st.roles(c.call_id)
    f = QAFinding(finding_id=st.next_id("QF", c.call_id), call_id=c.call_id, category=category, seg_id=i,
                  time=float(segs[i]["start"]), quote=quote, message=message,
                  role=roles.get(segs[i]["speaker"], "客戶"), created_at=_now())
    with st.lock:
        if not c.rules:
            c.rules = program_rules(c.call_id, st)
        r5 = next((r for r in c.rules if r.rule_id == "R-QA05"), None)
        if category == "improper_sales":
            if r5 is not None and i in r5.seg_ids and r5.status in ("suspect", "fail"):
                f.rule_id, f.affects = "R-QA05", "score"
        elif category == "unresolved":
            f.affects = "risk"
        c.findings.append(f)
        recompute(c.call_id, st)
    return f


# ---------------------------------------------------------------- 輔導卡（F-196）
def _items(st: ServiceQAStore, c: CallQA, raw_items: list[dict], strict: bool) -> list[CoachingItem]:
    segs = st.masked_dicts(c.call_id)
    out = []
    for n, it in enumerate(raw_items or [], 1):
        if not isinstance(it, dict):
            continue
        problem = mask_text(str(it.get("problem") or "")).strip()
        if not problem:
            raise QAError(f"第 {n} 項沒有寫問題")
        quote = mask_text(str(it.get("quote") or "")).strip()
        t = None
        if quote:
            if strict:
                t = float(segs[verify_quote(segs, quote, it.get("time"))]["start"])
            else:
                from .rules import parse_time
                t = parse_time(it.get("time"))
        rule_id = it.get("rule_id") or None
        out.append(CoachingItem(item_id=str(it.get("item_id") or f"CI-{c.call_id.replace('-', '')}-{n:02d}"),
                                problem=problem, quote=quote, time=t,
                                suggestion=mask_text(str(it.get("suggestion") or "")).strip(),
                                example=mask_text(str(it.get("example") or "")).strip(),
                                rule_id=rule_id, category=it.get("category") or None))
    return out


def draft_coaching(call_id: str, items: list[dict], note: str = "", store: ServiceQAStore | None = None) -> CoachingCard:
    st = _st(store)
    c = st.call(call_id)
    if c.coaching and c.coaching.status == "sent":
        raise QAError("輔導卡已經送出，不能再改")
    if not c.rules:
        raise QAError("先跑 run_scorecard 再寫輔導卡")
    if not c.failed_rules() and not c.findings:
        raise QAError("這通沒有扣分也沒有 AI 發現，不需要輔導卡")
    parsed = _items(st, c, items, strict=True)
    if not parsed:
        raise QAError("輔導卡至少要有一項")
    with st.lock:
        c.coaching = CoachingCard(call_id=c.call_id, agent_id=c.agent_id, agent_name=c.agent_name, status="draft",
                                  items=parsed, note=mask_text(note or ""), drafted_by="ai", updated_at=_now())
    return c.coaching


def update_coaching(call_id: str, items: list[dict] | None, note: str | None, actor_name: str,
                    store: ServiceQAStore | None = None) -> CoachingCard:
    """主管直接改輔導卡（PATCH）：原句可以不附；送出後不能改。"""
    st = _st(store)
    c = st.call(call_id)
    if c.coaching and c.coaching.status == "sent":
        raise QAError("輔導卡已經送出，不能再改")
    with st.lock:
        if c.coaching is None:
            c.coaching = CoachingCard(call_id=c.call_id, agent_id=c.agent_id, agent_name=c.agent_name,
                                      drafted_by="human")
        if items is not None:
            c.coaching.items = _items(st, c, items, strict=False)
        if note is not None:
            c.coaching.note = mask_text(note)
        c.coaching.edited_by_human, c.coaching.updated_at = True, _now()
    return c.coaching


SEND_ROLES = ("service_supervisor", "admin")


def check_supervisor(actor: dict | None) -> None:
    if isinstance(actor, dict) and actor.get("role") and actor.get("role") not in SEND_ROLES:
        raise QAError("送輔導要由「客服主管」確認")


def send_coaching(call_id: str, actor: dict | None, store: ServiceQAStore | None = None) -> CoachingCard:
    from ..auth.deps import actor_of
    from ..wealth import audit
    st = _st(store)
    c = st.call(call_id)
    check_supervisor(actor)
    if c.coaching is None or not c.coaching.items:
        raise QAError("這通還沒有輔導卡")
    if c.coaching.status == "sent":
        raise QAError("輔導卡已經送出")
    name, uid = actor_of(actor, "客服主管（虛構）")
    with st.lock:
        c.coaching.status, c.coaching.sent_at, c.coaching.sent_by = "sent", _now(), name
    audit.append(name, "send_coaching", c.call_id,
                 mask_obj({"agent_id": c.agent_id, "items": len(c.coaching.items), "score": c.score}), actor_id=uid)
    return c.coaching


# ---------------------------------------------------------------- 轉法遵（R-QA05 → 流程 C）
def escalation_seg_ids(c: CallQA) -> list[int]:
    ids: set[int] = set()
    for r in c.rules:
        if (r.rule_id == "R-QA05" and r.status in ("fail", "suspect")) or (r.rule_id == "R-QA03" and r.status == "fail"):
            ids.update(r.seg_ids)
    for f in c.findings:
        if f.category == "improper_sales":
            ids.add(f.seg_id)
    return sorted(ids)


def escalate(call_id: str, actor: dict | None, request: Any = None, note: str = "",
             store: ServiceQAStore | None = None) -> Escalation:
    """把不當推銷那段逐字稿（已遮罩，前後各帶一句）送流程 C：POST /api/compliance/reviews 的共用關卡，
    source_workflow=service_qa。流程 C 不在時回固定的 mock 結果。"""
    from ..auth.deps import actor_of
    from ..wealth import audit
    st = _st(store)
    c = st.call(call_id)
    if c.escalation is not None:
        return c.escalation
    ids = escalation_seg_ids(c)
    if not ids:
        raise QAError("這通沒有不當推銷或禁用語，不需要轉法遵")
    segs = st.segments(c.call_id)
    keep = sorted({j for i in ids for j in (i - 1, i, i + 1) if 0 <= j < len(segs)})
    lines = [f"客服通話 {c.call_id}（{c.topic}）｜客服 {c.agent_id} {c.agent_name}｜{c.started_at.replace('T', ' ')}",
             "以下是通話逐字稿節錄（已遮罩），由客服品質品檢轉送。"]
    lines += [f"[{mmss(s.start)}] {s.role}：{s.text}" for s in segs if s.seg_id in keep]
    if note:
        lines.append(f"客服主管備註：{mask_text(note)}")
    excerpt = "\n".join(lines)
    title = f"客服通話 {c.call_id} 不當推銷話術（客服品質轉送）"
    doc_type = "fund" if "基金" in excerpt else ("insurance" if "保險" in excerpt else "other")
    name, uid = actor_of(actor, "客服主管（虛構）")
    case_id, mock = "", False
    try:
        from ..api_compliance import CreateIn, create_review
        req = request if request is not None else SimpleNamespace(state=SimpleNamespace(user=actor))
        res = create_review(CreateIn(title=title, submitter_dept="客服中心", purpose="話術稿", doc_type=doc_type,
                                     text=excerpt, source_workflow="service_qa"), req)
        case_id = res.get("case_id", "")
    except ImportError:
        case_id, mock = f"CP-MOCK-{c.call_id.replace('-', '')}", True
    esc = Escalation(case_id=case_id, escalated_at=_now(), by=name, mock=mock, title=title, seg_ids=keep,
                     excerpt=excerpt)
    with st.lock:
        c.escalation = esc
    audit.append(name, "escalate_to_compliance", c.call_id, {"case_id": case_id, "seg_ids": keep, "mock": mock},
                 actor_id=uid)
    return esc


# ---------------------------------------------------------------- 摘要
def summary(store: ServiceQAStore | None = None) -> dict:
    st = _st(store)
    calls = st.calls()
    scored = [c for c in calls if c.status == "scored"]
    rules = st.scorecard["rules"]
    pass_rates, issues = [], []
    for r in rules:
        res = [x for c in scored for x in c.rules if x.rule_id == r["rule_id"]]
        passed = sum(1 for x in res if x.status != "fail")
        pass_rates.append({"rule_id": r["rule_id"], "label": r["label"], "passed": passed, "total": len(res)})
        if len(res) - passed:
            issues.append({"rule_id": r["rule_id"], "label": r["label"], "count": len(res) - passed})
    issues.sort(key=lambda x: -x["count"])  # sort 穩定：同次數照評分表順序
    callbacks = [{"call_id": c.call_id, "agent_name": c.agent_name, "topic": c.topic,
                  "reasons": list(c.risk.reasons), "score": c.score}
                 for c in scored if c.risk and c.risk.level == "high"]
    avg = round(sum(c.score or 0 for c in scored) / len(scored), 1) if scored else None
    risk_counts = {RISK_LABEL[k]: sum(1 for c in scored if c.risk and c.risk.level == k) for k in RISK_LABEL}
    return {"scored": len(scored), "total": len(calls), "avg_score": avg, "pass_rates": pass_rates,
            "top_issues": issues[:3], "callbacks": callbacks, "risk_counts": risk_counts,
            "ran_at": st.batch.get("ran_at") or None, "ran_by": st.batch.get("ran_by", ""),
            "batch_status": st.batch.get("status", "idle")}


def detail(call_id: str, store: ServiceQAStore | None = None) -> dict:
    st = _st(store)
    c = st.call(call_id)
    return mask_obj(c.public(st.segments(c.call_id)))


def preview(store: ServiceQAStore | None = None) -> list[dict]:
    """首頁海報用：已品檢的照結果；還沒品檢的用純程式初檢（規則＋情緒 fixture，不連網、不呼叫模型；不存）。"""
    st = _st(store)
    rows = []
    for c in st.calls():
        if c.status == "scored":
            rows.append({"call_id": c.call_id, "agent_name": c.agent_name, "topic": c.topic, "score": c.score,
                         "risk": c.risk.level if c.risk else "low", "reasons": list(c.risk.reasons) if c.risk else [],
                         "failed": c.failed_rules(), "preview": False})
            continue
        rules = program_rules(c.call_id, st)
        risk = compute_risk(st.raw_segments(c.call_id), st.roles(c.call_id),
                            _points(st, c.call_id, st.sentiment_fixture(c.call_id)), [], st.policy)
        rows.append({"call_id": c.call_id, "agent_name": c.agent_name, "topic": c.topic,
                     "score": compute_score(rules), "risk": risk.level, "reasons": risk.reasons,
                     "failed": [r.rule_id for r in rules if r.status == "fail"], "preview": True})
    return rows


__all__ = ["QAError", "run_rules", "compute_sentiment", "recompute", "reset_call", "finish", "add_finding",
           "draft_coaching", "update_coaching", "send_coaching", "check_supervisor", "escalate", "summary", "detail",
           "preview", "CATEGORY_LABEL"]


def call_id_of(args: dict, ctx: Any) -> str:
    """工具的 call_id：沒給就用 session 的通話（建 session 時 customer_id 放通話編號）。"""
    cid = str(args.get("call_id") or getattr(getattr(ctx, "session", None), "customer_id", "") or "").strip().upper()
    if not cid or cid == "ALL":
        raise QAError("要指定通話編號 call_id（例如 QA-03）")
    return get_store().call(cid).call_id
