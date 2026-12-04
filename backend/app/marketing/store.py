"""行銷資料與活動狀態（記憶體 store）：data/marketing/*.json（README 16.3）＋ B 的商品貨架與 policy。

- 資料夾預設 data/marketing，可用環境變數 MARKETING_DIR 改。商品與 elderly_age／risk_limits 讀 B 的
  data/wealth（get_wealth_store()），不另存一份。
- 活動、文案、任務、理專回寫的 opt_out 都在記憶體；reset()（「重置 Demo」）回到檔案的初始狀態。
- 本檔與本資料夾不 import LLM 閘道或模型 SDK（鐵律 23：名單與合規篩選由程式做）。
"""
from __future__ import annotations

import copy
import json
import os
import threading
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from ..config import REPO_ROOT
from ..wealth.store import get_wealth_store
from .types import (CHANNELS, TASK_STATUS, Campaign, Condition, Copy, Estimate, Funnel, LeadTask, PlanSection,
                    Segment)

DEFAULT_AS_OF = "2026-11-30"
FILES = ("customers", "segments", "advisors", "campaign_history", "channels", "policy_marketing", "campaigns")
TZ = timezone(timedelta(hours=8))


class MarketingError(ValueError):
    """行銷引擎的業務錯誤；訊息回給 Agent 或 API（400）。code 給 API 判斷狀態碼。"""

    def __init__(self, message: str, code: str = "invalid"):
        super().__init__(message)
        self.code = code          # invalid / not_found / forbidden_add_back / reason_required / blocked


def _items(raw: Any) -> list[dict]:
    if isinstance(raw, list):
        return raw
    if isinstance(raw, dict) and isinstance(raw.get("items"), list):
        return raw["items"]
    raise MarketingError("資料格式不對：應該是陣列或含 items 的物件")


def now_iso() -> str:
    return datetime.now(TZ).isoformat(timespec="seconds")


def mask_name(name: str) -> str:
    """王建民（虛構）→ 王○民；兩個字 → 王○。"""
    base = name.replace("（虛構）", "").strip()
    if len(base) <= 1:
        return base
    if len(base) == 2:
        return base[0] + "○"
    return base[0] + "○" * (len(base) - 2) + base[-1]


def _campaign_from_dict(d: dict) -> Campaign:
    seg = d.get("segment") or {}
    conds = [Condition(**{k: c[k] for k in ("field", "op", "value")}, label=c.get("label", ""))
             for c in seg.get("conditions", [])]
    return Campaign(
        campaign_id=d["campaign_id"], title=d["title"], tag=d.get("tag", ""), purpose=d["purpose"],
        product_ids=list(d.get("product_ids") or []), budget=int(d.get("budget") or 0),
        period_start=d.get("period_start", ""), period_end=d.get("period_end", ""),
        channels=list(d.get("channels") or ["advisor"]), status=d.get("status", "planning"),
        owner=d.get("owner", ""), created_at=d.get("created_at", ""), opportunity_id=d.get("opportunity_id"),
        segment=Segment(conditions=conds, count=int(seg.get("count") or 0)),
        compliance=dict(d.get("compliance") or {"status": "none", "case_id": None}),
        approval=dict(d.get("approval") or {"status": "none", "by": "", "at": "", "comment": ""}),
        dispatch=dict(d.get("dispatch") or {}),
    )


class MarketingStore:
    def __init__(self, data_dir: Path | str):
        self.data_dir = Path(data_dir)
        self.lock = threading.RLock()
        self.reset()

    # ---- 載入／重置 ----
    def reset(self) -> None:
        with self.lock:
            raw: dict[str, Any] = {}
            for name in FILES:
                path = self.data_dir / f"{name}.json"
                if not path.exists():
                    raise MarketingError(f"找不到行銷資料檔 {path}")
                raw[name] = json.loads(path.read_text(encoding="utf-8"))
            self._raw = raw
            self.as_of: str = raw["customers"].get("as_of") or DEFAULT_AS_OF
            self._customers: list[dict] = copy.deepcopy(_items(raw["customers"]))
            self._by_id = {c["customer_id"]: c for c in self._customers}
            self._segments = _items(raw["segments"])
            self._advisors = _items(raw["advisors"])
            self._history = _items(raw["campaign_history"])
            self._channels = {c["channel"]: c for c in _items(raw["channels"])}
            wealth = get_wealth_store()
            self.wealth = wealth
            wp = wealth.policy
            self.policy: dict = {**raw["policy_marketing"],
                                 "elderly_age": int(wp.get("elderly_age", 65)),
                                 "elderly_lockup_warn_months": int(wp.get("elderly_lockup_warn_months", 12)),
                                 "risk_limits": dict(wp.get("risk_limits") or {}),
                                 "banned_phrases": list(wp.get("banned_phrases") or [])}
            self._campaigns: dict[str, Campaign] = {d["campaign_id"]: _campaign_from_dict(d)
                                                    for d in _items(raw["campaigns"])}
            self._tasks: dict[str, LeadTask] = {}
            self._facts: dict[str, dict] = {}

    @property
    def as_of_date(self) -> date:
        return date.fromisoformat(self.as_of)

    # ---- 唯讀查詢 ----
    def customers(self) -> list[dict]:
        return self._customers

    def customer(self, cid: str) -> dict:
        c = self._by_id.get(cid)
        if c is None:
            raise MarketingError(f"找不到客戶 {cid}", "not_found")
        return c

    def segments(self) -> list[dict]:
        return self._segments

    def advisors(self) -> list[dict]:
        return self._advisors

    def channels(self) -> dict[str, dict]:
        return self._channels

    def history(self) -> list[dict]:
        return self._history

    def products(self) -> list[dict]:
        return self.wealth.products()

    def product(self, pid: str) -> dict:
        try:
            return self.wealth.product(pid)
        except ValueError as e:
            raise MarketingError(str(e), "not_found") from e

    def facts(self, cid: str) -> dict:
        """客群條件用的衍生欄位（segment.FIELDS）。以資料的 as_of（2026-11-30）為準，不看系統日期。"""
        f = self._facts.get(cid)
        if f is not None:
            return f
        c = self.customer(cid)
        a = self.as_of_date
        future = [t for t in c.get("td_maturities", []) if date.fromisoformat(t["date"]) > a]
        days = [(date.fromisoformat(t["date"]) - a).days for t in future]
        hs = c.get("holdings_summary") or {}
        invest = [hs.get(k, 0.0) for k in self.policy["opportunity_rules"]["OP-03"]["classes"]]
        contacts = [date.fromisoformat(x["date"]) for x in c.get("last_contacts", [])]
        latest = max([date.fromisoformat(c["last_txn_date"])] + contacts) if c.get("last_txn_date") else None
        f = {
            "age": c["age"], "segment": c["segment"], "aum": c["aum"], "cash_ratio": c["cash_ratio"],
            "td_maturity_days": min(days) if days else None,
            "td_maturity_months": sorted({t["month"] for t in future}),
            "td_amount": sum(t["amount"] for t in future),
            "risk_profile": c.get("risk_profile") or "未評估",
            "kyc_days_left": (date.fromisoformat(c["kyc_expiry"]) - a).days if c.get("kyc_expiry") else None,
            "held_products": list(c.get("held_products") or []),
            "max_class_ratio": max(invest) if invest else 0.0,
            "days_since_activity": (a - latest).days if latest else None,
            "advisor_id": c["advisor_id"],
        }
        self._facts[cid] = f
        return f

    def contacts_within(self, cid: str, days: int | None = None) -> int:
        """近 N 天（as_of 往回 0～N−1 天）收到幾次行銷。"""
        n = int(days or self.policy.get("contact_window_days", 30))
        a = self.as_of_date
        return sum(1 for x in self.customer(cid).get("last_contacts", [])
                   if 0 <= (a - date.fromisoformat(x["date"])).days < n)

    # ---- 活動 ----
    def campaigns(self) -> list[Campaign]:
        return sorted(self._campaigns.values(), key=lambda c: c.campaign_id)

    def campaign(self, campaign_id: str) -> Campaign:
        c = self._campaigns.get(campaign_id)
        if c is None:
            raise MarketingError(f"找不到活動 {campaign_id}", "not_found")
        return c

    def create_campaign(self, title: str, *, purpose: str = "reallocate", product_ids: list[str] | None = None,
                        budget: int = 0, period_start: str = "", period_end: str = "",
                        channels: list[str] | None = None, tag: str = "", owner: str = "",
                        opportunity_id: str | None = None, conditions: list[dict] | None = None) -> Campaign:
        from .types import PURPOSES
        if purpose not in PURPOSES:
            raise MarketingError(f"活動目的要是 {'、'.join(PURPOSES)} 之一")
        for pid in product_ids or []:
            self.product(pid)
        chans = list(channels or ["advisor", "line", "sms", "edm"])
        bad = [c for c in chans if c not in CHANNELS]
        if bad:
            raise MarketingError(f"不支援的通路 {bad}")
        with self.lock:
            n = max([int(k.split("-")[1]) for k in self._campaigns] + [0]) + 1
            cid = f"MK-{n:03d}"
            camp = Campaign(campaign_id=cid, title=title, tag=tag or title[:6], purpose=purpose,
                            product_ids=list(product_ids or []), budget=int(budget),
                            period_start=period_start, period_end=period_end, channels=chans,
                            owner=owner, created_at=now_iso(), opportunity_id=opportunity_id)
            self._campaigns[cid] = camp
            if conditions:
                self.set_segment(cid, conditions)
            return camp

    def set_segment(self, campaign_id: str, conditions: list[dict | Condition]) -> Campaign:
        """改客群條件 → 重算人數、漏斗、預估（PATCH /segment、build_segment 都走這裡）。"""
        from .segment import build_segment
        with self.lock:
            camp = self.campaign(campaign_id)
            camp.segment = build_segment(self, conditions)
            return self._rescreen(camp)

    def recompute(self, campaign_id: str) -> Campaign:
        from .segment import build_segment
        with self.lock:
            camp = self.campaign(campaign_id)
            camp.segment = build_segment(self, camp.segment.conditions)
            return self._rescreen(camp)

    def _rescreen(self, camp: Campaign) -> Campaign:
        from .estimate import estimate_campaign
        from .screening import screen_audience
        camp.funnel = screen_audience(self, camp.segment.customer_ids, camp.product_ids, camp.channels,
                                      overrides=camp.overrides)
        camp.estimate = estimate_campaign(self, camp.funnel, camp.product_ids, camp.channels, camp.budget)
        return camp

    def screen(self, campaign_id: str) -> Funnel:
        camp = self.campaign(campaign_id)
        if camp.funnel is None:
            self.recompute(campaign_id)
        return camp.funnel  # type: ignore[return-value]

    def estimate(self, campaign_id: str) -> Estimate:
        camp = self.campaign(campaign_id)
        if camp.estimate is None:
            self.recompute(campaign_id)
        return camp.estimate  # type: ignore[return-value]

    def add_back(self, campaign_id: str, customer_id: str, reason: str) -> Campaign:
        """手動加回（鐵律 23）：R-MK01～03 一律擋；R-MK05 要寫理由；不在排除清單的也擋。"""
        from .screening import check_add_back
        with self.lock:
            camp = self.campaign(campaign_id)
            if camp.funnel is None:
                self.recompute(campaign_id)
            excluded = {e.customer_id: e for e in camp.funnel.excluded}  # type: ignore[union-attr]
            if customer_id not in excluded:
                self.customer(customer_id)
                raise MarketingError(f"{customer_id} 不在這檔活動的排除清單，不需要加回", "invalid")
            check_add_back(self, customer_id, camp.product_ids, reason)
            camp.overrides[customer_id] = reason.strip()
            return self._rescreen(camp)

    def put_copy(self, campaign_id: str, copy_: Copy) -> Campaign:
        """存一篇文案（檢查由呼叫端先跑：C 的 run_ad_rules＋copy_rules.check_copy）。舊版放進 history。"""
        if copy_.channel not in CHANNELS:
            raise MarketingError(f"不支援的通路 {copy_.channel}")
        with self.lock:
            camp = self.campaign(campaign_id)
            old = camp.copies.get(copy_.channel)
            if old is not None:
                copy_.history = old.history + [{"version": old.version, "text": old.text, "checks": old.checks,
                                                "passed": old.passed, "by": old.by, "updated_at": old.updated_at}]
                copy_.version = old.version + 1
            copy_.updated_at = copy_.updated_at or now_iso()
            camp.copies[copy_.channel] = copy_
            return camp

    def put_section(self, campaign_id: str, section: PlanSection) -> Campaign:
        with self.lock:
            camp = self.campaign(campaign_id)
            section.updated_at = section.updated_at or now_iso()
            camp.plan = [s for s in camp.plan if s.section_id != section.section_id] + [section]
            return camp

    # ---- 派發與任務 ----
    def dispatch_blockers(self, campaign_id: str) -> list[str]:
        camp = self.campaign(campaign_id)
        out = []
        if camp.status in ("dispatched", "closed"):
            out.append("這檔活動已經派發過")
        if (camp.approval or {}).get("status") != "approved":
            out.append("行銷主管還沒核准企劃")
        if (camp.compliance or {}).get("status") not in ("approve", "conditional"):
            out.append("文案還沒經法遵核決同意（或修改後同意）")
        if camp.funnel is None or not camp.funnel.leads:
            out.append("名單是空的")
        return out

    def dispatch(self, campaign_id: str, by: str = "") -> Campaign:
        """依名單（R-MK09 之後的本波）每位客戶原本的理專建任務。**不發送任何簡訊、LINE、Email**（鐵律 24）。"""
        with self.lock:
            blockers = self.dispatch_blockers(campaign_id)
            if blockers:
                raise MarketingError("；".join(blockers), "blocked")
            camp = self.campaign(campaign_id)
            due = camp.period_end or (self.as_of_date + timedelta(days=int(self.policy.get("contact_due_days", 14)))).isoformat()
            at = now_iso()
            num = camp.campaign_id.replace("-", "")
            for i, lead in enumerate(camp.funnel.leads, start=1):  # type: ignore[union-attr]
                tid = f"LT-{num}-{i:03d}"
                self._tasks[tid] = LeadTask(
                    task_id=tid, campaign_id=camp.campaign_id, campaign_title=camp.title, tag=camp.tag,
                    customer_id=lead.customer_id, customer_name=self.customer(lead.customer_id)["name"],
                    advisor_id=lead.advisor_id, channels=list(lead.channels), due=due, created_at=at, updated_at=at)
            camp.status = "dispatched"
            camp.dispatch = {"at": at, "by": by, "by_advisor": dict(camp.funnel.by_advisor),  # type: ignore[union-attr]
                             "queued": len(camp.funnel.queued), "task_count": len(camp.funnel.leads),  # type: ignore[union-attr]
                             "progress": self._progress(camp.campaign_id)}
            return camp

    def _progress(self, campaign_id: str) -> dict[str, int]:
        ts = [t for t in self._tasks.values() if t.campaign_id == campaign_id]
        return {s: sum(1 for t in ts if t.status == s) for s in TASK_STATUS}

    def tasks(self, advisor_id: str | None = None, campaign_id: str | None = None) -> list[LeadTask]:
        return [t for t in sorted(self._tasks.values(), key=lambda t: t.task_id)
                if (advisor_id is None or t.advisor_id == advisor_id)
                and (campaign_id is None or t.campaign_id == campaign_id)]

    def task(self, task_id: str) -> LeadTask:
        t = self._tasks.get(task_id)
        if t is None:
            raise MarketingError(f"找不到任務 {task_id}", "not_found")
        return t

    def mark_task(self, task_id: str, status: str, opt_out: bool = False, note: str = "", by: str = "") -> LeadTask:
        """理專標記結果；opt_out=True → 客戶 opt_out 回寫，之後所有活動 R-MK01 剔除。"""
        if status not in TASK_STATUS:
            raise MarketingError(f"狀態要是 {'、'.join(TASK_STATUS)} 之一")
        with self.lock:
            t = self.task(task_id)
            t.status, t.note, t.updated_by, t.updated_at = status, note, by, now_iso()
            if opt_out:
                t.opt_out = True
                self.customer(t.customer_id)["opt_out"] = True
            camp = self._campaigns.get(t.campaign_id)
            if camp is not None and camp.dispatch:
                camp.dispatch["progress"] = self._progress(camp.campaign_id)
            return t

    def customer_tags(self, customer_ids: list[str] | None = None) -> dict[str, list[dict]]:
        """B 的客戶清單用：{customer_id: [{campaign_id, tag, task_id, status}]}（只看已派發的任務）。"""
        want = set(customer_ids) if customer_ids is not None else None
        out: dict[str, list[dict]] = {}
        for t in self.tasks():
            if want is not None and t.customer_id not in want:
                continue
            out.setdefault(t.customer_id, []).append(
                {"campaign_id": t.campaign_id, "tag": t.tag, "task_id": t.task_id, "status": t.status})
        return out


_STORE: MarketingStore | None = None
_STORE_DIR: Path | None = None


def marketing_dir() -> Path:
    value = os.getenv("MARKETING_DIR", "")
    return Path(value) if value.strip() else REPO_ROOT / "data" / "marketing"


def get_store() -> MarketingStore:
    """全程式共用一份；MARKETING_DIR 變了就重新載入。"""
    global _STORE, _STORE_DIR
    folder = marketing_dir()
    if _STORE is None or _STORE_DIR != folder:
        _STORE = MarketingStore(folder)
        _STORE_DIR = folder
    return _STORE


def reset() -> MarketingStore:
    """「重置 Demo」：回到 data/marketing 的初始狀態。"""
    store = get_store()
    store.reset()
    return store
