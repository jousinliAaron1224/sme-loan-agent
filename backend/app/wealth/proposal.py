"""建議書（proposal）狀態（F-24、F-25）：存在 session 裡（記憶體，重置就清空）。

結構照 README 第 11.6 節：封面、1～9 段、附錄。表格與數字由工具結果產生（`data`），文字段落由 Agent
用 write_section 寫（`text`），理專也可以在畫面上改（PATCH）。每個工具結果的數字都收進 `fact_values`，
給數字追溯（R-W14）用；搜到的知識庫段落收進 `citations`，給引用檢查用。
"""
from __future__ import annotations

import datetime as dt
import itertools
from dataclasses import dataclass, field
from typing import Any

SECTIONS = (
    ("cover", "封面", False),
    ("s1_profile", "1. 客戶概況與目標", True),
    ("s2_health", "2. 現況健檢", True),
    ("s3_goal", "3. 目標試算", True),
    ("s4_plans", "4. 建議方案比較", True),
    ("s5_products", "5. 建議商品說明", True),
    ("s6_stress", "6. 情境與壓力測試", True),
    ("s7_suitability", "7. 適合度說明與合規檢查結果", True),
    ("s8_disclosure", "8. 風險揭露與警語", False),
    ("s9_followup", "9. 後續追蹤", True),
    ("appendix", "附錄：資料來源與計算方法", False),
    ("client_summary", "客戶版摘要（白話一頁）", True),
    ("talking_points", "理專面談重點", True),
)
WRITABLE = tuple(sid for sid, _, writable in SECTIONS if writable)
AI_DISCLAIMER = "本建議書由 AI 輔助產生，經理財專員審閱"
STATUS_LABELS = {"draft": "草稿", "pending_review": "待主管覆核", "approved": "已核准", "returned": "主管退回"}

_counter = itertools.count(1)


@dataclass
class Section:
    section_id: str
    title: str
    writable: bool
    text: str = ""
    addresses: list[str] = field(default_factory=list)   # 這段說明了哪些 WARN（R-W07…）
    data: dict[str, Any] = field(default_factory=dict)   # 程式產生的表格資料
    updated_by: str = ""                                 # agent／advisor
    check: dict[str, Any] = field(default_factory=dict)  # 這段最近一次的段落檢查（數字、禁用語、引用）

    def public(self) -> dict:
        return {"section_id": self.section_id, "title": self.title, "writable": self.writable, "text": self.text,
                "addresses": self.addresses, "data": self.data, "updated_by": self.updated_by, "check": self.check}


@dataclass
class Proposal:
    proposal_id: str
    customer_id: str
    client_name: str
    advisor_name: str
    as_of: str
    created_at: str = field(default_factory=lambda: dt.datetime.now().isoformat(timespec="seconds"))
    status: str = "draft"
    sections: dict[str, Section] = field(default_factory=dict)
    plans: dict[str, dict] = field(default_factory=dict)        # plan_id → build_allocation 結果（＋stress）
    plan_inputs: dict[str, dict] = field(default_factory=dict)  # plan_id → 給合規檢查的 plan（items、sells…）
    recommended_plan_id: str = ""
    fact_values: list[float] = field(default_factory=list)
    fact_sources: list[str] = field(default_factory=list)       # 哪些工具結果收過數字（顯示用）
    citations: dict[str, dict] = field(default_factory=dict)    # 引用 ID → 段落
    compliance_history: list[dict] = field(default_factory=list)  # 只增不改
    revision_round: int = 0
    edits_since_check: bool = False
    review: dict[str, Any] = field(default_factory=dict)          # 最近一次送出／覆核
    review_history: list[dict] = field(default_factory=list)      # 歷次覆核決定（F-28），只增不改

    @classmethod
    def new(cls, customer_id: str, client_name: str, advisor_name: str, as_of: str) -> "Proposal":
        p = cls(proposal_id=f"PRP-{as_of.replace('-', '')}-{next(_counter):03d}", customer_id=customer_id,
                client_name=client_name, advisor_name=advisor_name, as_of=as_of)
        p.sections = {sid: Section(sid, title, writable) for sid, title, writable in SECTIONS}
        return p

    # ---- 狀態 ----
    @property
    def locked(self) -> bool:
        return self.status in ("pending_review", "approved")

    @property
    def latest_check(self) -> dict | None:
        return self.compliance_history[-1] if self.compliance_history else None

    def add_facts(self, source: str, result: Any) -> None:
        from .numbers import collect_facts
        values = collect_facts(result)
        self.fact_values.extend(values)
        if values and source not in self.fact_sources:
            self.fact_sources.append(source)

    # ---- 程式產生的段落 ----
    def cover_text(self) -> str:
        title = "示範銀行 投資建議書" + ("" if self.status == "approved" else "（草稿）")
        return (f"{title}\n客戶：{self.client_name}\n理財專員：{self.advisor_name}\n"
                f"資料日期：{self.as_of}\n文件編號：{self.proposal_id}\n狀態：{STATUS_LABELS[self.status]}\n"
                f"{AI_DISCLAIMER}。本文件為黑客松示範，所有客戶、商品與市場資料皆為虛構。")

    def disclosure_text(self, store) -> str:
        """第 8 段：依建議方案的商品自動帶入必要揭露（KB-DISC-01）與每檔費用。"""
        policy = store.policy
        plan = self.plans.get(self.recommended_plan_id)
        products = [store.product(i["product_id"]) for i in (plan or {}).get("items", []) if i["product_id"] != "deposit"]
        has_cap = any(p.get("distribution", {}).get("may_pay_from_capital") for p in products)
        has_fx = any(p.get("currency") != "TWD" for p in products)
        lines = []
        for d in policy["required_disclosures"]:
            when = d.get("when", "always")
            if d.get("location") == "cover":
                continue
            if when == "always" or (when == "has_capital_distribution" and has_cap) or (when == "has_foreign_currency" and has_fx):
                extra = "：外幣計價商品換回新臺幣時，可能因匯率變動而有損失。" if d["id"] == "fx" else "。"
                lines.append(f"- {d['text']}{extra}")
        for p in products:
            f = p.get("fees", {})
            lines.append(f"- {p['product_id']} {p['name']}：申購手續費 {f.get('subscription_pct', 0)}%、"
                         f"經理費（年）{f.get('management_pct', 0)}%、後收手續費 {f.get('deferred_pct', 0)}%。")
        return "\n".join(lines)

    def refresh_generated(self, store) -> None:
        self.sections["cover"].text = self.cover_text()
        self.sections["s8_disclosure"].text = self.disclosure_text(store)
        self.sections["appendix"].text = (
            "資料來源：示範銀行模擬資料（2011-01～2026-11 月報酬，非真實市場）。\n"
            "計算方法：年化報酬為幾何平均；年化波動為月報酬標準差乘以根號 12；最大回撤為淨值自高點的最大跌幅；"
            "PRR 為各商品金額比例乘以 RR 的加權平均，非整數無條件進位。\n"
            "引用：" + ("、".join(sorted(self.citations)) or "（無）"))

    # ---- 合規檢查輸入（plan-wealth-proposal.md 第 5 節） ----
    def compliance_input(self, store, client: dict, age: int, plan_id: str) -> dict:
        self.refresh_generated(store)
        return {
            "client": client, "age": age, "as_of": self.as_of,
            "plan": self.plan_inputs[plan_id],
            "sections": {sid: {"text": s.text, "addresses": s.addresses}
                         for sid, s in self.sections.items() if s.writable},
            "cover_text": self.sections["cover"].text,
            "disclosure_text": self.sections["s8_disclosure"].text,
            "facts": self.fact_values,
        }

    def unaddressed_warns(self) -> list[str]:
        check = self.latest_check
        if not check:
            return []
        addressed = {a for s in self.sections.values() for a in s.addresses}
        return [w for w in check.get("warns", []) if w not in addressed]

    def submit_problems(self) -> list[str]:
        """F-25 送出關卡：最新檢查沒有 BLOCK、每個 WARN 都有說明、檢查之後沒有再改過。"""
        problems = []
        if self.locked:
            problems.append(f"建議書目前是「{STATUS_LABELS[self.status]}」，不能再送出")
        check = self.latest_check
        if not check:
            problems.append("還沒有做合規檢查（check_compliance）")
        else:
            if check.get("block_count"):
                problems.append("最新一次合規檢查還有 BLOCK：" + "、".join(check.get("blocks", [])))
            missing = self.unaddressed_warns()
            if missing:
                problems.append("這些 WARN 還沒有在建議書裡說明（write_section 的 addresses）：" + "、".join(missing))
            if self.edits_since_check:
                problems.append("合規檢查之後建議書又被修改過，請重新檢查")
            if check.get("plan_id") != self.recommended_plan_id:
                problems.append("最新的合規檢查不是針對建議方案")
        return problems

    def public(self) -> dict:
        return {
            "proposal_id": self.proposal_id, "customer_id": self.customer_id, "client_name": self.client_name,
            "advisor_name": self.advisor_name, "as_of": self.as_of, "created_at": self.created_at,
            "status": self.status, "status_label": STATUS_LABELS[self.status], "locked": self.locked,
            "sections": [s.public() for s in self.sections.values()],
            "plans": self.plans, "recommended_plan_id": self.recommended_plan_id,
            "compliance_history": self.compliance_history, "revision_round": self.revision_round,
            "unaddressed_warns": self.unaddressed_warns(), "citations": self.citations,
            "fact_sources": self.fact_sources, "review": self.review, "review_history": self.review_history,
        }
