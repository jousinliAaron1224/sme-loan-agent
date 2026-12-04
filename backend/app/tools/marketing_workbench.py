"""流程 D 行銷企劃：工具與 API 共用的轉接層（不是工具，沒有 TOOL）。

活動狀態的正本在 D1 的 `app.marketing.store`（Campaign：客群、漏斗、預估、文案、企劃書、法遵、核准、派發、任務）。
這裡只放 D1 沒有、流程 D 的 Agent 需要的東西（記憶體，`reset()` 清空）：
- 數字追溯用的 facts、搜過的知識庫段落（write_plan_section 檢查用）、「AI 產生企劃」七步進度；
- 文案預檢：流程 C 的 `run_ad_rules`（R-CP01～15，規則只維持一份）＋ D1 的 `copy_rules.check_copy`（R-MK10、R-MK11、簡訊字數）；
- 送法遵：流程 C 的 `compliance.store.get_store().create_case(...)`；C 核決「修改後同意」時文案換成 C 的最新版本
  （每個通路一頁，頁首「【通路】」）。mock 模式由 D 這邊模擬「修改後同意」＋一處修訂（變更文件第 13 節）。
MarketingError 一律轉成 BankError（Agent 迴圈把它當工具錯誤回給模型）。鐵律 24：本檔不發送任何訊息。
"""
from __future__ import annotations

import re
import threading
from dataclasses import dataclass, field
from typing import Any

from ..bank.store import BankError

WORKFLOW_ID = "marketing_campaign"
CHANNELS = ("advisor", "line", "sms", "edm")
CHANNEL_LABEL = {"advisor": "理專話術", "line": "LINE", "sms": "簡訊", "edm": "EDM"}
MASS_CHANNELS = ("line", "sms", "edm")
STEPS = ((1, "讀目標與商品"), (2, "建客群"), (3, "篩名單"), (4, "預估成效"), (5, "寫企劃書"), (6, "寫文案"), (7, "完成"))
PLAN_SECTIONS = (  # 企劃書（變更文件第 11 節），id 用 D1 types.PlanSection 的：(id, 標題, Agent 可寫)
    ("cover", "封面", False), ("background", "一、背景與目標", True), ("audience", "二、目標客群", True),
    ("screening", "三、名單與合規篩選", False), ("product", "四、商品與適合度", False),
    ("channels", "五、通路與文案", False), ("estimate", "六、預估成效與預算", False),
    ("schedule", "七、執行時程與分工", True), ("risks", "八、風險與注意事項", True))
WRITABLE = tuple(s for s, _, w in PLAN_SECTIONS if w)
SECTION_TITLE = {s: t for s, t, _ in PLAN_SECTIONS}
AI_NOTICE = "本企劃書由 AI 協助撰寫草稿；名單、篩選、預估數字由程式計算，核准與派發由行銷主管決定。"
CONCLUSION_LABEL = {"approve": "同意", "conditional": "修改後同意", "reject": "不同意"}
NEGATIONS = ("不", "非", "並非", "未", "無法", "不得", "不代表", "不是")
# C 的 policy_compliance.json 沒有 ad_extra_phrases 時的備援（同 README 15.5.2）
FALLBACK_AD_EXTRA = {"banned": ["穩穩領", "不會虧", "零風險", "穩賺"], "need_source": ["最佳", "第一", "唯一"]}

_LOCK = threading.RLock()


# ================================================================ D1
def ms():
    from ..marketing.store import get_store
    return get_store()


def call(fn, *args, **kwargs):
    """呼叫 D1；MarketingError → BankError（保留 code 給 API 判斷狀態碼）。"""
    from ..marketing.store import MarketingError
    try:
        return fn(*args, **kwargs)
    except MarketingError as exc:
        err = BankError(str(exc))
        err.code = getattr(exc, "code", "invalid")  # type: ignore[attr-defined]
        raise err from exc


def campaign(campaign_id: str):
    return call(ms().campaign, campaign_id)


def policy() -> dict:
    return dict(ms().policy)


def as_of() -> str:
    return str(ms().as_of)


def product(product_id: str) -> dict:
    try:
        return ms().product(product_id) if product_id else {}
    except Exception:
        return {}


def products_of(camp) -> list[dict]:
    return [p for p in (product(pid) for pid in camp.product_ids) if p]


def opportunities() -> list[dict]:
    from ..marketing.opportunities import suggest_opportunities
    return [o.public() for o in suggest_opportunities(ms())]


# ================================================================ D2 自己的工作底稿
@dataclass
class Extra:
    facts: list[float] = field(default_factory=list)
    citations: dict[str, dict] = field(default_factory=dict)
    progress: dict[int, bool] = field(default_factory=dict)

    def add_facts(self, result: Any) -> None:
        from ..wealth.numbers import collect_facts
        self.facts.extend(collect_facts(result))


EXTRAS: dict[str, Extra] = {}


def extra(campaign_id: str) -> Extra:
    with _LOCK:
        return EXTRAS.setdefault(campaign_id, Extra())


def reset() -> None:
    """「重置 Demo」：D1 的活動、文案、任務、opt_out 回寫回到初始；D2 的工作底稿清空（主代理在 /api/reset 呼叫）。"""
    with _LOCK:
        EXTRAS.clear()
    try:
        ms().reset()
    except Exception:
        pass


def campaign_of(ctx):
    """工具用：session.customer_id 放活動編號（同流程 A 用 customer_id 放案號）。"""
    camp = campaign(ctx.customer_id)
    return camp, extra(camp.campaign_id)


def require_editable(camp) -> None:
    if camp.status in ("dispatched", "closed"):
        raise BankError("名單已派發，活動內容已鎖定")


def mark_step(camp, step: int) -> dict:
    extra(camp.campaign_id).progress[step] = True
    return {"type": "campaign_progress", "campaign_id": camp.campaign_id, "step": step,
            "label": dict(STEPS)[step], "done": True}


def progress_list(campaign_id: str) -> list[dict]:
    p = extra(campaign_id).progress
    return [{"step": n, "label": label, "done": bool(p.get(n))} for n, label in STEPS]


def funnel_summary(camp) -> dict:
    """給模型看的漏斗摘要（不給整份名單：Agent 不能挑人，鐵律 23）。"""
    f = camp.funnel
    if f is None:
        return {}
    return {"matched": f.matched, "final": f.final,
            "steps": [{"rule_id": s.rule_id, "label": s.label, "kind": s.kind, "removed": s.removed,
                       "remaining": s.remaining} for s in f.steps],
            "by_advisor": dict(f.by_advisor), "queued": len(f.queued), "kyc_update": len(f.kyc_update),
            "by_rule": dict(f.by_rule), "by_channel": dict(f.by_channel)}


# ================================================================ 企劃書段落（數字追溯，T-HN-099）
def _banned_phrases() -> list[str]:
    try:
        from ..compliance.rules import banned_list
        from ..compliance.store import get_store
        cs = get_store()
        pol = dict(cs.policy or {})
        pol.setdefault("ad_extra_phrases", FALLBACK_AD_EXTRA)
        return banned_list(pol, cs.banned_phrases)
    except Exception:
        return list(policy().get("banned_phrases", [])) + FALLBACK_AD_EXTRA["banned"]


def check_plan_text(ex: Extra, text: str) -> list[dict]:
    from ..kb.citations import find_citations
    from ..wealth.numbers import untraced_numbers
    problems = []
    for raw in untraced_numbers(text, ex.facts):
        problems.append({"kind": "number", "rule_id": "", "text": raw,
                         "message": f"數字「{raw}」在工具結果裡找不到；請改成工具算出來的值或刪掉"})
    for phrase in _banned_phrases():
        start = text.find(phrase)
        while start >= 0:
            if not any(text[max(0, start - 4):start].endswith(n) for n in NEGATIONS):
                problems.append({"kind": "phrase", "rule_id": "R-CP01", "text": phrase,
                                 "message": f"不能寫「{phrase}」（保本、保證獲利或誇大用語）"})
                break
            start = text.find(phrase, start + 1)
    for cid in find_citations(text):
        if cid not in ex.citations:
            problems.append({"kind": "citation", "rule_id": "", "text": cid,
                             "message": f"引用 {cid} 不是這個活動搜過的段落；請先 search_bank_docs 再引用"})
    return problems


def save_section(camp, section_id: str, text: str, by: str) -> None:
    from ..marketing.types import PlanSection
    call(ms().put_section, camp.campaign_id, PlanSection(section_id=section_id, title=SECTION_TITLE[section_id],
                                                         text=text, by=by))


# ================================================================ 文案預檢（F-137，T-HN-100）
def _c_policy() -> tuple[dict, list[str], list[dict]]:
    try:
        from ..compliance.store import get_store
        cs = get_store()
        pol, banned, shelf = dict(cs.policy or {}), list(cs.banned_phrases), list(cs.shelf)
    except Exception:
        pol, banned, shelf = {}, list(policy().get("banned_phrases", [])), []
    pol.setdefault("ad_extra_phrases", FALLBACK_AD_EXTRA)
    return pol, banned, shelf or ms().products()


def precheck(channel: str, text: str, product_ids: list[str] | None = None) -> dict:
    """C 的 run_ad_rules（大眾通路當「其他」文件、不帶商品；理專話術當基金文件、帶活動商品）＋D1 的 check_copy。
    有 BLOCK → ok=False。純程式，不經模型。"""
    from ..marketing.copy_rules import check_copy
    pol, banned, shelf = _c_policy()
    mass = channel in MASS_CHANNELS
    pids = [] if mass else list(product_ids or [])
    try:
        from ..compliance.rules import run_ad_rules
        results = list(run_ad_rules([text], "fund" if pids else "other", pids, pol, banned, shelf=shelf))
    except ImportError:
        results = []
    results += check_copy(channel, text, ms().policy, ms().products())
    blocks = sum(1 for r in results if r.get("severity") == "BLOCK")
    return {"ok": blocks == 0, "block_count": blocks, "warn_count": sum(1 for r in results if r.get("severity") == "WARN"),
            "chars": len(text), "results": results}


def save_copy(camp, channel: str, text: str, by: str) -> Any:
    from ..marketing.types import Copy
    check = precheck(channel, text, camp.product_ids)
    call(ms().put_copy, camp.campaign_id, Copy(channel=channel, text=text, checks=check["results"],
                                               passed=check["ok"], by=by))
    return camp.copies[channel]


def copy_event(camp, channel: str) -> dict:
    return {"type": "copy_checked", "campaign_id": camp.campaign_id, "channel": channel,
            "copy": camp.copies[channel].public()}


def copies_ready(camp) -> bool:
    return all(ch in camp.copies and camp.copies[ch].passed for ch in camp.channels)


# ================================================================ 法遵（F-138，T-HN-101）
def pack_pages(camp) -> list[str]:
    return [f"【{CHANNEL_LABEL[ch]}】\n{camp.copies[ch].text}" for ch in camp.channels if ch in camp.copies]


def _unpack(pages: list[str]) -> dict[str, str]:
    by_label = {v: k for k, v in CHANNEL_LABEL.items()}
    out = {}
    for p in pages:
        m = re.match(r"\s*【([^】]+)】\s*\n?(.*)", p or "", re.S)
        if m and m.group(1) in by_label:
            out[by_label[m.group(1)]] = m.group(2).strip()
    return out


def c_create_case(title: str, pages: list[str]) -> dict:
    """建 C1 案件（source_workflow=marketing_campaign、送審單位行銷企劃部）；C 拿不到時回固定 mock（CP-1xx、審查中）。"""
    try:
        from ..compliance.store import get_store
    except ImportError:
        return {"case_id": "CP-101", "mock": True}
    case = get_store().create_case(title, "fund", "行銷企劃部", "行銷文案", pages=pages, source_workflow=WORKFLOW_ID)
    return {"case_id": case.case_id, "mock": False}


def sync_compliance(camp) -> dict:
    """C 已核決 → 用 C 的結論；「修改後同意」且 C 有新版本 → 文案換成修訂稿（by=compliance）。"""
    comp = camp.compliance
    if not comp.get("case_id") or comp.get("mock_c"):
        return comp
    try:
        from ..compliance.store import get_store
        case = get_store().case(comp["case_id"])
    except Exception:
        return comp
    chosen = getattr(case.opinion, "chosen", None)
    if not chosen or case.status != "signed":
        return comp
    comp.update({"status": chosen, "simulated": False, "decided_by": case.opinion.signed_by})
    if camp.status == "compliance":
        camp.status = "approval"
    version = case.current()
    if chosen == "conditional" and version is not None and version.no > int(comp.get("applied_version") or 1):
        changed = []
        for ch, text in _unpack(version.pages).items():
            if ch in camp.copies and camp.copies[ch].text != text:
                changed.append({"channel": ch, "before": camp.copies[ch].text, "after": text})
                save_copy(camp, ch, text, "compliance")
        comp["applied_version"] = version.no
        comp["revisions"] = list(comp.get("revisions") or []) + changed
        comp["revised_channels"] = sorted(set(comp.get("revised_channels", [])) | {c["channel"] for c in changed})
    return comp


def compliance_text(camp) -> str:
    c = camp.compliance or {}
    status = c.get("status") or "none"
    if status == "none" or not c.get("case_id"):
        return "未送"
    label = CONCLUSION_LABEL.get(status, "審查中")
    return f"{label}（{c['case_id']}）" + ("・示範模式模擬" if c.get("simulated") else "")


def is_mock_mode() -> bool:
    try:
        from ..llm.gateway import get_gateway
        return get_gateway().provider_name == "mock"
    except Exception:
        return False


MOCK_REVISION = ("advisor", "面談時請先確認客戶 KYC 風險屬性與商品風險等級相符，並說明配息可能由本金支付。")


def simulate_conditional(camp) -> None:
    """mock 模式：C 回「修改後同意」並附一處修訂（只記在 D 這邊；C 的案件仍是審查中，C 真的核決後以 C 為準）。"""
    ch, sentence = MOCK_REVISION
    revisions = []
    if ch in camp.copies and sentence not in camp.copies[ch].text:
        before = camp.copies[ch].text
        after = before.rstrip() + sentence
        save_copy(camp, ch, after, "compliance")
        revisions.append({"channel": ch, "before": before, "after": after,
                          "note": "法遵修訂：補充適合度確認與配息來源說明"})
    camp.compliance.update({"status": "conditional", "simulated": True, "revised_channels": [ch],
                            "revisions": revisions})
    camp.status = "approval"


# ================================================================ 對外內容（API、確認卡、海報共用）
def plan_data(camp) -> dict:
    """企劃書程式產生的段落資料（封面、三～六、七的期間）；Agent 寫的段落文字在 campaign.plan。"""
    f, est = camp.funnel, camp.estimate
    prods = products_of(camp)
    pol = policy()
    return {
        "cover": {"campaign_id": camp.campaign_id, "title": camp.title, "owner": camp.owner,
                  "period_start": camp.period_start, "period_end": camp.period_end, "status": camp.status,
                  "ai_notice": AI_NOTICE},
        "screening": funnel_summary(camp) or None,
        "product": [{"product_id": p.get("product_id"), "name": p.get("name"), "rr": p.get("rr"),
                     "currency": p.get("currency"),
                     "may_pay_from_capital": (p.get("distribution") or {}).get("may_pay_from_capital"),
                     "elderly_note": f"{pol.get('elderly_age', 65)} 歲以上客戶僅限理專面談並加強說明（R-MK04）"}
                    for p in prods],
        "channels": {"copies": {ch: {"text": c.text, "passed": c.passed, "version": c.version}
                                for ch, c in camp.copies.items()}, "compliance": compliance_text(camp)},
        "estimate": est.public() if est else None,
        "schedule": {"dispatch_date": camp.period_start, "contact_due_days": pol.get("contact_due_days", 14),
                     "period_end": camp.period_end},
        "funnel_final": f.final if f else None,
    }


def pending_actions(camp) -> list[dict]:
    if not camp.session_id:
        return []
    try:
        from ..main import sessions
        s = sessions.get(camp.session_id)
    except Exception:
        return []
    if s is None:
        return []
    return [{"action_id": p.action_id, "tool": p.tool, "card": p.card, "session_id": camp.session_id}
            for p in s.pending if p.status == "pending"]


def campaign_public(campaign_id: str) -> dict:
    """GET /api/marketing/campaigns/{id}：D1 的 Campaign.public()，再加 D2 的欄位。"""
    camp = campaign(campaign_id)
    sync_compliance(camp)
    d = camp.public()
    d["compliance"]["text"] = compliance_text(camp)
    names = advisor_names()
    f = d.get("funnel")
    if f:  # 名單、排除清單帶理專姓名；by_advisor 另給帶姓名的清單（by_advisor 本身形狀不變）
        for key in ("leads", "queued", "excluded", "kyc_update"):
            for row in f.get(key) or []:
                row["advisor_name"] = names.get(row.get("advisor_id"), row.get("advisor_id"))
        f["by_advisor_list"] = [{"advisor_id": a, "advisor_name": names.get(a, a), "count": n}
                                for a, n in sorted((f.get("by_advisor") or {}).items())]
    prods = products_of(camp)
    first = prods[0] if prods else {}
    d.update({"progress": progress_list(campaign_id), "pending_actions": pending_actions(camp),
              "plan_data": plan_data(camp), "plan_sections": [{"section_id": s, "title": t, "writable": w}
                                                               for s, t, w in PLAN_SECTIONS],
              "ai_notice": AI_NOTICE, "products": prods, "product_id": first.get("product_id"),
              "product_name": first.get("name"), "product_rr": first.get("rr"),
              "compliance_detail": d["compliance"]})
    return d


def advisor_names() -> dict[str, str]:
    try:
        return {a.get("advisor_id"): a.get("name", a.get("advisor_id")) for a in ms().advisors()}
    except Exception:
        return {}


def summary_row(camp) -> dict:
    sync_compliance(camp)
    return {**camp.summary(), "compliance_text": compliance_text(camp)}


def actor_role(ctx) -> str:
    actor = getattr(ctx.session, "actor", None) if ctx.session is not None else None
    return str(actor.get("role") or "") if isinstance(actor, dict) else ""
