"""流程 D 介面約定（README 第 16 節；D2 工具／API、D3 前端照這裡的欄位；之後只能「加」欄位，不能改名或刪除）。

狀態放在模組層級的記憶體 store（`marketing/store.py`），按「重置 Demo」回到 `data/marketing/` 的初始狀態。
API 回應一律用各 dataclass 的 `public()`（dict），欄位名跟 frontend/src/marketing/types.ts 一致。
規則與計算全部是純程式（鐵律 23），本資料夾**不 import LLM 閘道或任何模型 SDK**（T-HN-094～098 掃描）。

──── D1 提供的函式（D2 照這些名字呼叫）────
marketing/store.py
    get_store() -> MarketingStore           # 單例；reset() 重新載入 data/marketing/（含客戶 opt_out 回寫、任務）
    MarketingStore.as_of: str ; .as_of_date: date ; .policy: dict（policy_marketing＋B 的 elderly_age 等）
    .customers() / .customer(cid)            # 找不到 → MarketingError
    .facts(cid) -> dict                      # 條件用的衍生欄位（segment.FIELDS）
    .segments() / .advisors() / .channels() / .history() / .product(pid)
    .campaigns() / .campaign(cid) / .create_campaign(...) -> Campaign      # MK-00x 接續
    .set_segment(campaign_id, conditions) -> Campaign                       # 驗證 → 算人數 → 漏斗 → 預估
    .recompute(campaign_id) -> Campaign                                     # 依目前條件與加回名單重算
    .add_back(campaign_id, customer_id, reason) -> Campaign                 # R-MK01～03 擋；R-MK05 要理由
    .put_copy(campaign_id, Copy) -> Campaign ; .put_section(campaign_id, PlanSection) -> Campaign
    .dispatch_blockers(campaign_id) -> list[str]   # [] 才能派發（主管核准＋法遵同意／修改後同意）
    .dispatch(campaign_id, by) -> Campaign          # 建 LeadTask；不發任何訊息（鐵律 24）
    .tasks(advisor_id=None, campaign_id=None) -> list[LeadTask] ; .task(task_id)
    .mark_task(task_id, status, opt_out=False, note="", by="") -> LeadTask  # opt_out → 客戶 opt_out=True
    .customer_tags(customer_ids=None) -> {customer_id: [{"campaign_id", "tag", "task_id", "status"}]}
    .reset()
marketing/opportunities.py  suggest_opportunities(store, limit=5) -> list[Opportunity]
marketing/segment.py        validate_conditions(conds) -> list[Condition]（不合法 → SegmentError）
                            build_segment(store, conds) -> Segment ; describe(cond) -> str
marketing/screening.py      screen_audience(store, customer_ids, product_ids, channels, overrides=None) -> Funnel
                            check_add_back(store, customer_id, product_ids, reason) -> None（不行 → MarketingError）
marketing/estimate.py       estimate_campaign(store, funnel, product_ids, channels, budget) -> Estimate
marketing/copy_rules.py     check_copy(channel, text, policy, products) -> list[RuleResult]   # R-MK10、R-MK11、簡訊字數
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

# ---- 代碼表 -------------------------------------------------------------
CAMPAIGN_STATUS = ("planning", "compliance", "approval", "dispatched", "closed")
STATUS_LABEL = {"planning": "企劃中", "compliance": "待法遵", "approval": "待主管",
                "dispatched": "已派發", "closed": "已結案"}
PURPOSES = ("reallocate", "kyc_update", "checkup", "new_product", "reactivate")
PURPOSE_LABEL = {"reallocate": "轉配置", "kyc_update": "邀約更新 KYC", "checkup": "健診",
                 "new_product": "新商品", "reactivate": "喚醒沉睡客戶"}
CHANNELS = ("advisor", "line", "sms", "edm")                 # 理專電話／面談、LINE、簡訊、EDM
MASS_CHANNELS = ("line", "sms", "edm")                       # 大眾通路（R-MK04、R-MK06、R-MK10、R-MK11）
CHANNEL_LABEL = {"advisor": "理專話術", "line": "LINE", "sms": "簡訊", "edm": "EDM"}
APPROVAL_STATUS = ("none", "pending", "approved", "rejected")   # 未送、待核准、已核准、退回
COMPLIANCE_STATUS = ("none", "reviewing", "approve", "conditional", "reject")  # 未送、審查中、同意、修改後同意、不同意
COMPLIANCE_LABEL = {"none": "未送", "reviewing": "審查中", "approve": "同意",
                    "conditional": "修改後同意", "reject": "不同意"}
TASK_STATUS = ("todo", "contacted", "interested", "not_needed")   # 待聯繫、已聯繫、有興趣、不需要
TASK_LABEL = {"todo": "待聯繫", "contacted": "已聯繫", "interested": "有興趣", "not_needed": "不需要"}
STEP_KINDS = ("exclude", "restrict", "queue")                # 剔除、只限理專通路、排到下一波
# 條件運算子：eq ne gt gte lt lte between[lo,hi] in[...] not_in[...]（欄位允許哪些見 segment.FIELDS）
OPS = ("eq", "ne", "gt", "gte", "lt", "lte", "between", "in", "not_in")


@dataclass
class Condition:
    field: str                   # segment.FIELDS 的 key：age、segment、aum、cash_ratio、td_maturity_days…
    op: str                      # OPS
    value: Any                   # 數字、字串、[lo, hi]、[...]
    label: str = ""              # 程式產生的 chip 文字，例如「年齡 35～64」

    def public(self) -> dict:
        return asdict(self)


@dataclass
class Segment:
    conditions: list[Condition] = field(default_factory=list)
    count: int = 0
    customer_ids: list[str] = field(default_factory=list)      # 內部用；public() 不回（太長）
    profile: dict[str, list[dict]] = field(default_factory=dict)
    # profile = {"age"|"aum"|"risk_profile"|"segment"|"advisor": [{"key", "label", "count"}]}

    def public(self) -> dict:
        return {"conditions": [c.public() for c in self.conditions], "count": self.count, "profile": self.profile}


@dataclass
class FunnelStep:
    rule_id: str | None          # None＝第一層「符合客群條件」
    label: str                   # 「拒絕行銷」「風險屬性不適合」…
    kind: str                    # STEP_KINDS；第一層用 "start"
    removed: int                 # 這層剔掉（restrict＝限縮通路、queue＝排到下一波）的人數
    remaining: int               # 這層之後名單剩幾人（restrict 不減人）

    def public(self) -> dict:
        return asdict(self)


@dataclass
class Lead:
    customer_id: str
    name: str                    # 遮罩：王○民
    segment: str
    advisor_id: str
    age: int
    channels: list[str]          # 這位客戶這檔活動可用的通路（已套 R-MK04／R-MK06）
    restrictions: list[str] = field(default_factory=list)   # 套到的限制規則：R-MK04、R-MK06
    added_back: bool = False
    reason: str = ""             # 手動加回的理由
    wave: int = 1                # 1＝本波；2＝R-MK09 排到下一波

    def public(self) -> dict:
        return asdict(self)


@dataclass
class Excluded:
    customer_id: str
    name: str                    # 遮罩
    advisor_id: str
    rule_id: str                 # R-MK01／02／03／05
    reason: str                  # 一句話，數字由程式帶入
    can_add_back: bool           # 只有 R-MK05 是 True

    def public(self) -> dict:
        return asdict(self)


@dataclass
class Funnel:
    steps: list[FunnelStep] = field(default_factory=list)
    leads: list[Lead] = field(default_factory=list)          # 最終名單（本波，wave=1）
    queued: list[Lead] = field(default_factory=list)         # R-MK09 排到下一波（wave=2）
    excluded: list[Excluded] = field(default_factory=list)   # 排除清單（含 R-MK03）
    kyc_update: list[Excluded] = field(default_factory=list) # 「需先更新 KYC」清單（R-MK03 那些人）
    matched: int = 0             # 符合客群條件
    final: int = 0               # 最終名單人數（= len(leads)）
    by_advisor: dict[str, int] = field(default_factory=dict)          # 本波每位理專幾人
    by_advisor_queued: dict[str, int] = field(default_factory=dict)   # 排到下一波每位理專幾人
    by_rule: dict[str, int] = field(default_factory=dict)             # 每條規則影響人數（含 R-MK04／06 限縮）
    by_channel: dict[str, int] = field(default_factory=dict)          # 本波名單各通路可觸及人數

    def public(self) -> dict:
        return asdict(self)


@dataclass
class Estimate:
    reach: int = 0               # 觸及＝最終名單人數
    responses: int = 0
    response_rate: float = 0.0   # responses / reach（4 位小數）
    conversions: int = 0
    conversion_rate: float = 0.0
    new_assets: int = 0          # 預估新增資產（元，取到萬）
    cost: int = 0                # 預估成本（元）
    fee_revenue: int = 0         # 預估手續費收入＝新增資產×商品申購手續費率
    roi: float | None = None     # (fee_revenue − cost) / cost
    budget: int = 0
    within_budget: bool = True
    by_channel: list[dict] = field(default_factory=list)   # {channel, leads, primary, responses, conversions, cost}
    by_group: list[dict] = field(default_factory=list)     # {segment, channel, leads, response_rate, conversion_rate, samples, low_sample, source}
    low_sample: bool = False
    low_sample_segments: list[str] = field(default_factory=list)
    explain: dict[str, str] = field(default_factory=dict)  # 每個數字「怎麼算的」
    assumptions: dict[str, Any] = field(default_factory=dict)

    def public(self) -> dict:
        return asdict(self)


@dataclass
class Copy:
    channel: str                 # CHANNELS
    text: str
    version: int = 1
    checks: list[dict] = field(default_factory=list)    # RuleResult（C 的 run_ad_rules＋copy_rules.check_copy）
    passed: bool = False         # 沒有 BLOCK
    by: str = "ai"               # ai / human / compliance（法遵修改後同意的修訂稿）
    updated_at: str = ""
    history: list[dict] = field(default_factory=list)   # 之前的版本 {version, text, checks, passed, by}

    def public(self) -> dict:
        d = asdict(self)
        d["block_count"] = sum(1 for c in self.checks if c.get("severity") == "BLOCK")
        d["warn_count"] = sum(1 for c in self.checks if c.get("severity") == "WARN")
        d["chars"] = len(self.text)
        return d


@dataclass
class PlanSection:
    section_id: str              # cover / background / audience / screening / product / channels / estimate / schedule / risks
    title: str
    text: str = ""
    by: str = "program"          # program / ai
    updated_at: str = ""

    def public(self) -> dict:
        return asdict(self)


@dataclass
class Campaign:
    campaign_id: str             # MK-001
    title: str
    tag: str                     # 理專客戶清單上的活動標籤，例如「年底定存」
    purpose: str                 # PURPOSES
    product_ids: list[str]       # 貨架商品；邀約更新 KYC 等可以是 []
    budget: int
    period_start: str
    period_end: str
    channels: list[str]          # 活動用的通路（順序＝主要通路優先序）
    status: str = "planning"     # CAMPAIGN_STATUS
    owner: str = ""              # 企劃人 user_id
    created_at: str = ""
    opportunity_id: str | None = None
    segment: Segment = field(default_factory=Segment)
    funnel: Funnel | None = None
    estimate: Estimate | None = None
    overrides: dict[str, str] = field(default_factory=dict)      # 手動加回 {customer_id: 理由}
    copies: dict[str, Copy] = field(default_factory=dict)        # {channel: Copy}
    plan: list[PlanSection] = field(default_factory=list)
    compliance: dict[str, Any] = field(default_factory=lambda: {"status": "none", "case_id": None})
    approval: dict[str, Any] = field(default_factory=lambda: {"status": "none", "by": "", "at": "", "comment": ""})
    dispatch: dict[str, Any] = field(default_factory=dict)
    # dispatch = {"at", "by", "by_advisor": {A001: n}, "queued": n, "task_count": n, "progress": {TASK_STATUS: n}}
    is_mock: bool = True
    session_id: str = ""

    def public(self) -> dict:
        return {
            "campaign_id": self.campaign_id, "title": self.title, "tag": self.tag,
            "purpose": self.purpose, "purpose_label": PURPOSE_LABEL.get(self.purpose, self.purpose),
            "product_ids": list(self.product_ids), "budget": self.budget,
            "period_start": self.period_start, "period_end": self.period_end, "channels": list(self.channels),
            "status": self.status, "status_label": STATUS_LABEL.get(self.status, self.status),
            "owner": self.owner, "created_at": self.created_at, "opportunity_id": self.opportunity_id,
            "segment": self.segment.public(),
            "funnel": self.funnel.public() if self.funnel else None,
            "estimate": self.estimate.public() if self.estimate else None,
            "overrides": dict(self.overrides),
            "copies": {ch: c.public() for ch, c in self.copies.items()},
            "plan": [s.public() for s in self.plan],
            "compliance": {**self.compliance,
                           "label": COMPLIANCE_LABEL.get(self.compliance.get("status") or "none", "")},
            "approval": dict(self.approval), "dispatch": dict(self.dispatch),
            "is_mock": self.is_mock, "session_id": self.session_id,
        }

    def summary(self) -> dict:
        """活動清單用的精簡版（左欄、首頁海報）。"""
        return {"campaign_id": self.campaign_id, "title": self.title, "tag": self.tag,
                "status": self.status, "status_label": STATUS_LABEL.get(self.status, self.status),
                "purpose": self.purpose, "product_ids": list(self.product_ids),
                "period_start": self.period_start, "period_end": self.period_end,
                "segment_count": self.segment.count,
                "final": self.funnel.final if self.funnel else None,
                "compliance_status": self.compliance.get("status") or "none",
                "approval_status": self.approval.get("status") or "none",
                "dispatch": dict(self.dispatch)}


@dataclass
class Opportunity:
    op_id: str                   # OP-01～OP-05
    title: str
    count: int
    purpose: str                 # PURPOSES
    product_ids: list[str]
    reason: str                  # 一句話，數字由程式帶入
    conditions: list[Condition] = field(default_factory=list)   # 「用這個」帶入客群條件
    tag: str = ""                # 建議的活動標籤
    stats: dict[str, Any] = field(default_factory=dict)          # 例如 {"td_total": 定存到期合計}

    def public(self) -> dict:
        d = asdict(self)
        d["conditions"] = [c.public() for c in self.conditions]
        return d


@dataclass
class LeadTask:
    task_id: str                 # LT-MK001-001
    campaign_id: str
    campaign_title: str
    tag: str
    customer_id: str
    customer_name: str           # 理專看自己的客戶：全名（虛構）
    advisor_id: str
    channels: list[str]
    status: str = "todo"         # TASK_STATUS
    opt_out: bool = False        # 理專勾「拒絕行銷」→ 回寫客戶 opt_out=True
    note: str = ""
    due: str = ""                # 聯繫期限（活動 period_end）
    created_at: str = ""
    updated_at: str = ""
    updated_by: str = ""

    def public(self) -> dict:
        d = asdict(self)
        d["status_label"] = TASK_LABEL.get(self.status, self.status)
        return d
