"""流程 E（投研報告，README 第 17 節）：投研工具與 API 共用的小工具。本檔沒有 TOOL（registry 會略過）。

月報正本是 E1 的 `app.research.types.Report`（存在 `research.store.get_store()`）；這裡只補 Report 沒有的工作狀態
（`EXTRA[report_id]`：檢查歷史、審稿次數、改過沒重檢、發布請求、進度、法遵修訂稿），重置 Demo 時 `reset_extra()` 清掉。
Agent 的 session 用 customer_id＝報告編號（RS-2026-11），工具用 ctx.customer_id 找報告。
"""
from __future__ import annotations

import copy
import json
import re
import threading
from typing import Any

from ..bank.store import BankError

PROGRESS_STEPS = ("市場快照", "顯著變動", "新聞與總經", "圖表", "觀點表", "撰寫", "規則檢查", "完成")
TOOL_STEP = {"get_market_snapshot": 1, "detect_moves": 2, "get_news": 3, "get_macro": 3, "make_chart": 4,
             "propose_house_view": 5, "write_report_section": 6, "check_research": 7}
CLIENT_KEYS = ("cover", "highlights", "market_review", "house_view", "risk_scenarios", "appendix")
PLAIN_WORDS = {"利差": "利息差距（利差）", "殖利率": "利率（殖利率）"}
RESEARCH_DEPT = "財富管理部投資研究科"
KB_SECTION_CHARS = 460   # 每段進知識庫的上限：一段一個段落 → 段落 ID＝Section.public()["kb_id"]（RS-2026-11-05＝資產觀點）
MOCK_REVISION = "（法遵修訂）本報告內容為一般市場資訊，非針對個別客戶之投資建議；投資前請依自身風險屬性審慎評估。"

_ID = re.compile(r"[A-Z]{1,3}-[A-Za-z0-9_]+(?:-[A-Za-z0-9_]+)*")
_BRACKET = re.compile(r"\[([^\[\]]+)\]")


def cited_ids(text: str) -> list[str]:
    out: dict[str, None] = {}
    for g in _BRACKET.findall(text or ""):
        for i in _ID.findall(g):
            out.setdefault(i, None)
    return list(out)


def now_text() -> str:
    from ..wealth import audit
    return audit.now_text()


def rstore():
    from ..research.store import get_store
    return get_store()


# ---------------------------------------------------------------- 工作狀態
EXTRA: dict[str, dict] = {}
_lock = threading.Lock()


def extra(r) -> dict:
    with _lock:
        return EXTRA.setdefault(r.report_id, {"checks": [], "edits_since_check": False, "review_runs": 0,
                                              "publish_request": None, "progress": {}, "client_check": None,
                                              "client_pages": None, "revision_round": 0})


def reset_extra() -> None:
    with _lock:
        EXTRA.clear()


def get_report(report_id: str, create: bool = True):
    """E1 store 的報告；第一次起草時補觀點表起點與第 6 段風險情境的 facts。"""
    from ..research.snapshot import risk_scenarios
    from ..research.types import Fact
    st = rstore()
    try:
        r = st.report(report_id)
    except KeyError:
        if not create:
            return None
        m = re.fullmatch(r"RS-(\d{4})-(\d{2})", report_id or "")
        if not m:
            raise BankError(f"沒有這份報告：{report_id}")
        r = st.create_report(as_of=st.as_of if st.as_of.startswith(f"{m.group(1)}-{m.group(2)}") else None)
    if r.house_view is None and r.status != "published":
        r.house_view = st.initial_house_view(r.as_of)
        try:
            rs = risk_scenarios(st, r.as_of)
            r.add_facts([Fact(**f) for f in rs["facts"]])
            extra(r)["risk"] = rs
        except Exception as exc:  # noqa: BLE001 — 算不出來不擋起草
            extra(r)["risk"] = {"error": str(exc), "scenarios": []}
    return r


def report_of(ctx):
    r = get_report(ctx.customer_id)
    if ctx.session is not None and not r.session_id:
        r.session_id = ctx.session.session_id
    return r


def require_editable(r) -> None:
    if r.locked or r.status == "published":
        raise BankError(f"{r.report_id} 已發布，已鎖定")


def publish_pending(r) -> bool:
    req = extra(r).get("publish_request")
    if not req:
        return False
    try:
        from ..main import sessions
        s = sessions.get(req.get("session_id", ""))
        return bool(s and s.pending_action(req.get("action_id", "")))
    except Exception:  # noqa: BLE001
        return True


def refresh_status(r) -> str:
    """狀態由進度推出來：起草中 → 審稿中 → 待法遵 → 待發布 → 已發布。"""
    if r.locked or r.status == "published":
        r.status = "published"
    elif publish_pending(r):
        r.status = "pending_publish"
    elif r.compliance.status == "submitted":
        r.status = "pending_compliance"
    elif extra(r)["review_runs"] or r.compliance.status == "signed":
        r.status = "reviewing"
    else:
        r.status = "drafting"
    return r.status


def public(r) -> dict:
    """GET /api/research/reports/{id} 的回應：E1 的 Report.public() 再加 E2 的工作狀態。"""
    refresh_status(r)
    x = extra(r)
    d = r.public()
    d.update({
        "progress": [{"step": i, "label": lb, "done": bool(x["progress"].get(i))} for i, lb in enumerate(PROGRESS_STEPS, 1)],
        "checks": x["checks"], "edits_since_check": x["edits_since_check"], "review_runs": x["review_runs"],
        "client_check": x["client_check"], "client_pages": x["client_pages"],
        "publish_request": x["publish_request"] if publish_pending(r) else None,
        "publish_problems": [] if r.locked else publish_problems(r),
        "risk": x.get("risk"),
    })
    return d


def mark_progress(r, tool: str) -> dict | None:
    step = TOOL_STEP.get(tool)
    if not step:
        return None
    extra(r)["progress"][step] = True
    return progress_event(r, step)


# ---------------------------------------------------------------- 事件（README 17 串流事件）
def progress_event(r, step: int, done: bool = True) -> dict:
    return {"type": "report_progress", "report_id": r.report_id, "step": step, "label": PROGRESS_STEPS[step - 1], "done": done}


def section_event(r, section_ids: list[str]) -> dict:
    return {"type": "section_updated", "report_id": r.report_id, "section_ids": section_ids, "report": public(r)}


def house_view_event(r) -> dict:
    return {"type": "house_view_updated", "report_id": r.report_id, "house_view": r.house_view.public() if r.house_view else None}


def with_events(r, tool: str, result: dict, events: list[dict] | None = None) -> dict:
    out = dict(result)
    out["_events"] = [e for e in [mark_progress(r, tool)] if e] + list(events or [])
    return out


# ---------------------------------------------------------------- 段落（write_report_section、PATCH 共用）
def writable(r, section_id: str):
    s = r.section(section_id)
    if s is None or s.by == "program" or s.key in ("cover", "appendix"):
        return None
    return s


def check_section_text(r, fact_text: str, view_text: str) -> list[dict]:
    """寫入前：數字追溯（R-RS01）、出處 ID 存在（R-RS02／R-RS09）。價位預測等交給 check_research。"""
    from ..research.rules import known_ids, traceable_facts
    from ..wealth.numbers import untraced_numbers
    problems = []
    for raw in untraced_numbers(f"{fact_text}\n{view_text}", traceable_facts(r)):
        problems.append({"kind": "number", "rule_id": "R-RS01", "text": raw,
                         "message": f"數字「{raw}」在工具結果裡找不到；請改成工具算出來的值或刪掉"})
    known = known_ids(r)
    for rule, text in (("R-RS02", fact_text), ("R-RS09", view_text)):
        for cid in cited_ids(text):
            if cid not in known and not cid.startswith("KB-"):
                problems.append({"kind": "source", "rule_id": rule, "text": cid,
                                 "message": f"出處 {cid} 不存在；先用 get_news／get_macro／get_market_snapshot 取得資料再引用"})
    return problems


def apply_section(r, section_id: str, fact_text: str | None, view_text: str | None, by: str) -> dict:
    s = writable(r, section_id)
    if s is None:
        ids = [x.section_id for x in r.sections if writable(r, x.section_id)]
        return {"status": "rejected", "section_id": section_id,
                "problems": [{"kind": "section", "rule_id": "", "text": section_id,
                              "message": f"月報沒有可寫的段落 {section_id}；可寫：{'、'.join(ids)}"}]}
    ft = s.fact_text if fact_text is None else fact_text
    vt = s.view_text if view_text is None else view_text
    problems = check_section_text(r, ft, vt)
    if problems and by == "agent":
        return {"status": "rejected", "section_id": section_id, "problems": problems}
    s.fact_text, s.view_text, s.by = ft, vt, by
    s.version += 1
    s.updated_at = now_text()
    extra(r)["edits_since_check"] = True
    return {"status": "saved" if not problems else "saved_with_problems", "section_id": section_id,
            "problems": problems, "section": s.public(r.report_id)}


# ---------------------------------------------------------------- 觀點表（propose_house_view、PUT API 共用）
def _asset_code(name: str) -> str:
    from ..research.types import ASSET_CLASSES, ASSET_LABEL
    name = str(name or "").strip()
    if name in ASSET_CLASSES:
        return name
    return next((k for k, v in ASSET_LABEL.items() if v == name), name)


def _view_code(v: str) -> str:
    from ..research.types import VIEW_LABEL
    v = str(v or "").strip()
    return next((k for k, lb in VIEW_LABEL.items() if lb == v), v.lower())


def apply_house_view(r, views: list[dict], by: str) -> dict:
    """證據 ID 不存在 → 整批拒絕（T-HN-111）；變更但證據 < 2 → 寫入並提醒（R-RS06 會擋）。"""
    from ..research.rules import known_ids, validate_house_view
    hv = r.house_view
    items = []
    for v in views:
        code = _asset_code(v.get("asset_class"))
        it = hv.item(code)
        items.append({"asset_class": code, "view": _view_code(v.get("view")), "reason": str(v.get("reason") or "").strip(),
                      "evidence": [str(e).strip() for e in (v.get("evidence") or v.get("evidence_ids") or []) if str(e).strip()],
                      "prev_view": it.prev_view if it else None})
    res = validate_house_view(items, known_ids(r), rstore().policy)
    if not res["ok"]:
        raise BankError("觀點表沒有寫入：" + "；".join(res["errors"]))
    for i in items:
        it = hv.item(i["asset_class"])
        it.view, it.reason, it.evidence = i["view"], i["reason"], i["evidence"]
    hv.updated_by = by
    extra(r)["edits_since_check"] = True
    min_ev = int(rstore().policy.get("min_evidence_for_change", 2))
    warnings = [{"asset_class": it.asset_class, "rule_id": "R-RS06",
                 "message": f"{it.label} 觀點變更要有理由且至少 {min_ev} 個證據（目前 {len(it.evidence)} 個）"}
                for it in hv.items if it.changed and (not it.reason or len(it.evidence) < min_ev)]
    return {"status": "saved", "house_view": hv.public(), "warnings": warnings}


# ---------------------------------------------------------------- 規則檢查
def run_check(r, edition: str = "advisor") -> dict:
    from ..research.rules import check_research
    result = check_research(r, rstore(), edition)
    x = extra(r)
    if edition == "advisor":
        r.check_rounds += 1
        result["round"] = r.check_rounds
        r.last_check = result
        x["checks"].append(result)
        x["edits_since_check"] = False
        if result.get("block_count"):
            x["revision_round"] += 1
    else:
        x["client_check"] = result
    return result


# ---------------------------------------------------------------- AI 審稿員（唯讀、不帶工具）
REVIEWER_TOOLS: tuple = ()


def reviewer_view(r) -> dict:
    """審稿員看的唯讀快照：各段、觀點表、顯著變動、總經、引用到的新聞標題、最新檢查。看不到撰寫 Agent 的對話。"""
    st = rstore()
    cited = {i for s in r.sections for i in cited_ids(s.fact_text + s.view_text)}
    if r.house_view:
        cited |= {e for it in r.house_view.items for e in it.evidence}
    news = {n["news_id"]: n["title"] for n in st.news() if n["news_id"] in cited}
    return {"report_id": r.report_id, "as_of": r.as_of,
            "sections": [{k: s.public(r.report_id)[k] for k in ("section_id", "key", "title", "fact_text", "view_text")}
                         for s in r.sections if s.by != "program"],
            "house_view": r.house_view.public() if r.house_view else None,
            "moves": [m.public() for m in r.moves], "macro": st.macro(), "news_titles": news,
            "latest_check": {k: (r.last_check or {}).get(k) for k in ("round", "block_count", "warn_count", "blocks", "warns")}}


def rule_questions(view: dict, limits: dict | None = None) -> list[dict]:
    """規則產生的審稿題目（模型失敗時的退路；mock 審稿員也用這個）。回 [{q_id, severity, section_id, question, evidence}]。"""
    qs: list[dict] = []
    items = (view.get("house_view") or {}).get("items", [])
    changed = [i for i in items if i.get("changed")]
    cpi = next((m for m in view.get("macro", []) if "CPI" in str(m.get("name", "")).upper()), None)
    bond = next((i for i in changed if i["asset_class"] == "ig_bond" and i["view"] == "overweight"), None)
    if bond and cpi and float(cpi.get("latest") or 0) > float(cpi.get("previous") or 0):
        qs.append({"severity": "high", "section_id": "s5",
                   "question": f"加碼{bond['label']}的理由引用降息預期，但總經資料的{cpi['name']}仍高於前值，是否矛盾？",
                   "evidence": [cpi["indicator_id"]] + list(bond.get("evidence") or [])})
    for i in changed:
        if i is bond and qs:
            continue
        qs.append({"severity": "medium" if qs else "high", "section_id": "s5",
                   "question": f"{i['label']}由{i['prev_view_label']}改為{i['view_label']}，引用的證據能否支持？是否有反向證據？",
                   "evidence": list(i.get("evidence") or [])})
    moves = [m for m in view.get("moves", []) if m.get("kind") == "sigma"]
    if moves:
        qs.append({"severity": "medium", "section_id": "s4",
                   "question": f"{moves[0]['label']} 的顯著變動，第 4 段寫的原因有沒有新聞佐證？沒有的話是否應標「原因待觀察」？",
                   "evidence": [moves[0]["move_id"]]})
    lo, hi = (limits or {}).get("min", 3), (limits or {}).get("max", 6)
    if len(qs) < lo:
        qs.append({"severity": "low", "section_id": "s2",
                   "question": f"市場回顧引用的報酬是否都以 {view.get('as_of')} 為基準日？年初至今與 1 年報酬的期間是否一致？",
                   "evidence": []})
    if len(qs) < lo:
        qs.append({"severity": "low", "section_id": "s7", "question": "理專面談重點是否可能被理解為推介特定商品？", "evidence": []})
    qs = qs[:max(hi, 1)]
    for n, q in enumerate(qs, 1):
        q["q_id"] = f"RQ-{n:02d}"
    return qs


def parse_questions(text: str, limits: dict) -> list[dict]:
    from ..credit.reviewer import parse_llm_questions
    out = []
    for n, q in enumerate(parse_llm_questions(text, {"review_questions": limits}), 1):
        ev = [str(e.get("label") if isinstance(e, dict) else e) for e in q.get("evidence") or []]
        sid = q.get("section_id") if re.fullmatch(r"s[1-7]", str(q.get("section_id"))) else "s5"
        out.append({"q_id": f"RQ-{n:02d}", "severity": q["severity"], "section_id": sid, "question": q["question"], "evidence": ev})
    return out


def run_review(r) -> dict:
    from ..llm.gateway import get_gateway
    from ..research.types import ReviewQuestion
    from ..workflows.research_report import reviewer_prompt
    limits = rstore().policy.get("review_questions") or {"min": 3, "max": 6}
    view = reviewer_view(r)
    source, model, fallback = "llm", "", ""
    try:
        resp = get_gateway().complete(reviewer_prompt(limits), [{"role": "user", "content": json.dumps(view, ensure_ascii=False)}],
                                      list(REVIEWER_TOOLS))
        model = f"{resp.provider} / {resp.model}"
        questions = parse_questions(resp.text, limits)
    except Exception as exc:  # noqa: BLE001 — 模型失敗或格式不合：改用規則題目（標 source=rules）
        questions, source, fallback = rule_questions(view, limits), "rules", f"模型審稿沒有完成（{exc}），改用規則產生的題目"
    old = {q.question: q for q in r.review_questions}
    new = []
    for q in questions:
        prev = old.get(q["question"])
        new.append(ReviewQuestion(q_id=q["q_id"], severity=q["severity"], section_id=q["section_id"], question=q["question"],
                                  evidence=q["evidence"], status=prev.status if prev else "open", reply=prev.reply if prev else ""))
    r.review_questions = new
    extra(r)["review_runs"] += 1
    refresh_status(r)
    qs = [q.public() for q in new]
    return {"status": "reviewed", "run": extra(r)["review_runs"], "source": source, "model": model, "fallback": fallback,
            "questions": qs, "high_count": sum(1 for q in new if q.severity == "high")}


# ---------------------------------------------------------------- 客戶版與法遵（F-170）
def _plain(text: str, policy: dict) -> str:
    out = text or ""
    for p in policy.get("internal_phrases") or ():
        out = out.replace(p, "")
    for k, v in PLAIN_WORDS.items():
        if v not in out:
            out = out.replace(k, v)
    return out


def build_client(r) -> list:
    """理專版 → 客戶版段落：1、2（只留事實區前兩句）、5（觀點與一句理由）、6、附（客戶版聲明）；沒有第 7 段。"""
    from ..research.store import appendix_text, cover_text
    policy = rstore().policy
    out = []
    for s in r.sections:
        if s.key not in CLIENT_KEYS:
            continue
        c = copy.deepcopy(s)
        if s.key == "cover":
            c.fact_text = cover_text(r).replace("｜狀態", "（客戶版）｜狀態")
        elif s.key == "appendix":
            c.fact_text = appendix_text(r, policy, "client")
        elif s.key == "market_review":
            c.fact_text = _plain("".join([x for x in re.split(r"(?<=。)", s.fact_text) if x.strip()][:2]), policy)
            c.view_text = ""
        elif s.key == "house_view":
            lines = [f"{it.label}：{it.public()['view_label']}" + (f"，{it.reason.split('。')[0]}" if it.reason else "")
                     for it in (r.house_view.items if r.house_view else [])]
            c.view_text = _plain("。".join(lines) + "。", policy)
        else:
            c.fact_text, c.view_text = _plain(s.fact_text, policy), _plain(s.view_text, policy)
        out.append(c)
    return out


def client_pages(r) -> list[str]:
    return ["\n\n".join(f"{s.title}\n{s.text()}" for s in r.client_sections)]


def send_to_compliance(r) -> None:
    """送流程 C 的共用法遵關卡（F-122）。C 不可用時用固定 mock 結果（修改後同意＋修訂稿），demo 不卡住。"""
    from ..research.types import ComplianceLink
    try:
        from ..compliance.store import get_store
        case = get_store().create_case(f"{r.report_id} {r.title}（客戶版）", "other", RESEARCH_DEPT, "研究報告（客戶版）",
                                       pages=client_pages(r), source_workflow="research_report")
        r.compliance = ComplianceLink(case_id=case.case_id, status="submitted")
    except Exception:  # noqa: BLE001 — ImportError（C 沒合併）或 C 出錯
        r.compliance = ComplianceLink(case_id=f"CP-MOCK-{r.report_id}", status="signed", conclusion="conditional",
                                      signed_at=now_text(), revised=True)
        extra(r)["client_pages"] = [client_pages(r)[0] + "\n" + MOCK_REVISION]
    refresh_status(r)


def sync_compliance(r) -> dict:
    """讀流程 C 案件：核決後記結論；修改後同意時客戶版換成法遵的修訂稿（client_pages）。"""
    link = r.compliance
    if link.status != "submitted":
        return link.public()
    try:
        from ..compliance.store import get_store
        case = get_store().case(link.case_id)
    except Exception:  # noqa: BLE001
        return link.public()
    if case.status == "signed":
        link.status = "signed"
        link.conclusion = case.opinion.chosen or case.opinion.suggested or ""
        link.signed_at = case.opinion.signed_at or now_text()
        if link.conclusion == "conditional" and len(case.versions) > 1:
            extra(r)["client_pages"] = list(case.current().pages)
            link.revised = True
    refresh_status(r)
    return link.public()


# ---------------------------------------------------------------- 發布
def publish_problems(r) -> list[str]:
    sync_compliance(r)
    out, x = [], extra(r)
    if r.last_check is None:
        out.append("還沒有跑規則檢查（check_research）")
    elif r.last_check.get("block_count"):
        out.append(f"最新規則檢查還有 BLOCK：{'、'.join(r.last_check.get('blocks', []))}")
    elif x["edits_since_check"]:
        out.append("檢查之後報告又改過：請再跑一次規則檢查")
    if not x["review_runs"]:
        out.append("還沒有請 AI 審稿員審稿")
    elif r.open_high():
        out.append(f"AI 審稿員還有 {r.open_high()} 題 high 沒處理")
    if r.compliance.status == "not_submitted":
        out.append("還沒有產生客戶版並送法遵")
    elif r.compliance.status != "signed":
        out.append("客戶版法遵還沒核決")
    elif r.compliance.conclusion == "reject":
        out.append("客戶版法遵不同意：請修改後重新送審")
    return out


def kb_markdown(r) -> str:
    """發布進知識庫的理專版：第 1～8 段各一個段落（≤ KB_SECTION_CHARS），段落 ID＝Section.public()["kb_id"]。"""
    lines = ["> 本文件為黑客松示範用虛構資料，與任何真實銀行無關。", ""]
    for s in sorted(r.sections, key=lambda x: x.no):
        if s.no == 0:
            continue
        body = s.text()
        if s.key == "house_view" and r.house_view:
            rows = "；".join(f"{it.label} {it.public()['prev_view_label']}→{it.public()['view_label']}" for it in r.house_view.items)
            body = f"研究部本月對各類資產（股票、債券、美元）的看法：{rows}。\n{body}"
        body = " ".join(x.strip() for x in body.splitlines() if x.strip()) or "（本段無內容）"
        if len(body) > KB_SECTION_CHARS:
            body = body[:KB_SECTION_CHARS - 1] + "…"
        lines += [f"## {s.no}. {s.title}", "", body, ""]
    return "\n".join(lines)


def kb_document(r):
    from ..kb.loader import KBDocument
    return KBDocument(doc_id=r.report_id, title=f"示範銀行研究部 {r.title}（理專版）", category="研究",
                      audience=["advisor"], version=f"{r.report_id}-v1", effective_date=r.as_of,
                      body=kb_markdown(r), path=f"(runtime) {r.report_id}.md")
