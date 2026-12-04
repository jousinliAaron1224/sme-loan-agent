"""流程 A：授信報告（F-63，README 13.6）。結構化資料：表格與數字由程式依工具結果產生，文字段落由 Agent 用 write_section 寫。

跟流程 B 的 `Proposal` 放在同一個欄位（`session.proposal`），對外形狀也一樣（`public()` 多 `kind`、`case_id`、`review_questions`），
所以 Agent 迴圈的 `proposal_updated`／`compliance_result` 事件、段落檢查、前端面板都共用（docs/plan-credit-memo.md 第 1 節）。
"""
from __future__ import annotations

import datetime as dt
import itertools
from dataclasses import dataclass, field
from typing import Any

from ..wealth.proposal import Section

KIND = "credit"
STATUS_LABELS = {"draft": "草稿", "pending_review": "待審查部審查", "approved": "審查部核准",
                 "conditional": "審查部附條件核准", "returned": "審查部退件"}
SECTIONS: list[tuple[str, str, bool]] = [
    ("c0_cover", "封面", False),
    ("c1_summary", "1 案由摘要", True),
    ("c2_borrower", "2 借戶概況", True),
    ("c3_business", "3 業務與產業", True),
    ("c4_financials", "4 財務分析", True),
    ("c5_relationship", "5 往來實績", True),
    ("c6_findings", "6 交叉驗證疑點與說明", True),
    ("c7_need", "7 資金用途與額度試算", True),
    ("c8_repayment", "8 還款來源", True),
    ("c9_collateral", "9 擔保與保證", False),
    ("c10_score", "10 5P 與內部評等", True),
    ("c11_risks", "11 風險與減緩措施", True),
    ("c12_terms", "12 授信條件建議", True),
    ("c13_compliance", "13 合規檢查結果（WARN 說明）", True),
    ("c14_review", "14 AI 審查員提問與 RM 回覆", False),
    ("c15_appendix", "附 出處與計算方法", False),
]
WRITABLE = tuple(sid for sid, _, w in SECTIONS if w)
DEFAULT_DISCLAIMER = "本授信報告由 AI 輔助產生，經 RM 審閱；內容為建議，不代表核貸決定"
RM_NAME = "陳經理（虛構）"
# 工具結果 → 審查員快照的欄位名（credit/reviewer.py 的 view）
VIEW_KEYS = {"analyze_financials": "financials", "analyze_bank_relationship": "relationship", "cross_validate": "crossval",
             "estimate_credit_need": "need", "evaluate_collateral": "collateral", "score_credit": "score",
             "propose_terms": "terms", "get_external_checks": "external", "check_documents": "documents"}

_counter = itertools.count(1)


def _now() -> str:
    from ..wealth.audit import now_text
    return now_text()


@dataclass
class CreditReport:
    report_id: str
    case_id: str
    customer_id: str
    borrower_name: str
    rm_name: str
    as_of: str
    kind: str = KIND
    created_at: str = field(default_factory=lambda: dt.datetime.now().isoformat(timespec="seconds"))
    status: str = "draft"
    sections: dict[str, Section] = field(default_factory=dict)
    results: dict[str, dict] = field(default_factory=dict)          # 工具名 → 最新結果（給合規檢查與審查員）
    case_override: dict[str, Any] = field(default_factory=dict)     # RM 在對話中改的案件條件（例如改成擔保）
    recorded_findings: list[dict] = field(default_factory=list)     # 第 6 段表格存的疑點（R-C03 比對用）
    fact_values: list[float] = field(default_factory=list)
    fact_sources: list[str] = field(default_factory=list)
    citations: dict[str, dict] = field(default_factory=dict)
    compliance_history: list[dict] = field(default_factory=list)    # 只增不改
    review_questions: list[dict] = field(default_factory=list)      # AI 審查員的題目＋RM 回覆
    review_runs: int = 0
    revision_round: int = 0
    edits_since_check: bool = False
    review: dict[str, Any] = field(default_factory=dict)            # 送審／審查部決定
    review_history: list[dict] = field(default_factory=list)
    disclaimer: str = DEFAULT_DISCLAIMER
    case_view: dict[str, Any] = field(default_factory=dict)         # 封面用（遮罩過）

    @classmethod
    def new(cls, case: dict, borrower: dict, as_of: str, disclaimer: str | None = None) -> "CreditReport":
        r = cls(report_id=f"CRM-{as_of.replace('-', '')}-{next(_counter):03d}", case_id=case["case_id"],
                customer_id=case["customer_id"], borrower_name=borrower.get("name", ""),
                rm_name=case.get("rm_name") or RM_NAME, as_of=as_of, disclaimer=disclaimer or DEFAULT_DISCLAIMER)
        r.sections = {sid: Section(sid, title, writable) for sid, title, writable in SECTIONS}
        r.case_view = {"case": case, "borrower": borrower}
        return r

    # ---- 跟 Proposal 相容的介面 ----
    @property
    def proposal_id(self) -> str:
        return self.report_id

    @property
    def locked(self) -> bool:
        return self.status in ("pending_review", "approved", "conditional")

    @property
    def latest_check(self) -> dict | None:
        return self.compliance_history[-1] if self.compliance_history else None

    def add_facts(self, source: str, result: Any) -> None:
        from ..wealth.numbers import collect_facts
        values = collect_facts(result)
        self.fact_values.extend(values)
        if values and source not in self.fact_sources:
            self.fact_sources.append(source)

    def effective_case(self) -> dict:
        case = dict(self.case_view.get("case") or {})
        case.update(self.case_override)
        return case

    # ---- 程式產生的段落 ----
    def cover_text(self) -> str:
        from .masking import mask_ids
        case, b = self.effective_case(), self.case_view.get("borrower") or {}
        title = "示範銀行 授信報告" + ("" if self.status in ("approved", "conditional") else "（草稿）")
        amount = case.get("requested_amount") or 0
        return mask_ids(
            f"{title}\n案號：{self.case_id}\n借戶：{self.borrower_name}（統編 {b.get('tax_id', '')}）\n"
            f"RM：{self.rm_name}\n申請：{case.get('purpose_text', '')}，NT${amount:,}，{case.get('tenor_months', '')} 個月，"
            f"{'擔保' if case.get('secured') else '無擔保'}\n資料日期：{self.as_of}\n文件編號：{self.report_id}\n"
            f"狀態：{STATUS_LABELS[self.status]}\n{self.disclaimer}。本文件為黑客松示範，所有借戶、財報與聯徵資料皆為虛構模擬資料。")

    def summary_data(self) -> dict:
        case, terms = self.effective_case(), self.results.get("propose_terms") or {}
        score = self.results.get("score_credit") or {}
        cv = self.results.get("cross_validate") or {}
        return {"申請": {"金額": case.get("requested_amount"), "期限（月）": case.get("tenor_months"),
                         "擔保": "擔保" if case.get("secured") else "無擔保", "用途": case.get("purpose_text")},
                "建議": {"金額": terms.get("amount"), "期限（月）": terms.get("tenor_months"),
                         "利率區間": terms.get("rate_band"), "核決層級": terms.get("approval_level")},
                "評等": score.get("rating"), "疑點": {"high": cv.get("high_count", 0), "medium": cv.get("medium_count", 0),
                                                     "low": cv.get("low_count", 0)}}

    def refresh_generated(self, store=None) -> None:
        self.sections["c0_cover"].text = self.cover_text()
        self.sections["c1_summary"].data = self.summary_data()
        col = self.results.get("evaluate_collateral")
        if col:
            items = "；".join(f"{i.get('type')} 估值 NT${i.get('appraised_value', 0):,}，放款值 NT${i.get('loan_value', 0):,}"
                             for i in col.get("items", [])) or "無擔保品"
            g = (f"申請信保，保證成數 {col.get('guarantee_ratio', 0):.0%}，保證金額 NT${col.get('guaranteed_amount', 0):,}"
                 if col.get("sme_guarantee_requested") else "未申請信保")
            self.sections["c9_collateral"].text = f"擔保品：{items}。{g}。"
        self.sections["c14_review"].data = {"questions": self.review_questions}
        self.sections["c14_review"].text = "\n".join(
            f"{q['question_id']}（{q['severity']}）{q['question']}\n　RM 回覆：{q.get('answer') or '（尚未回覆）'}"
            for q in self.review_questions)
        self.sections["c15_appendix"].text = (
            "資料來源：示範銀行模擬資料（財報、401 申報、帳戶入帳、聯徵與外部資料皆為虛構）。\n"
            "計算方法：流動比率＝流動資產／流動負債；DSO＝應收帳款／營收×365；DIO＝存貨／銷貨成本×365；"
            "DPO＝應付帳款／銷貨成本×365；營運週轉天數＝DSO＋DIO－DPO；營運週轉金需求＝預估日營收×營運週轉天數；"
            "週轉金建議上限＝需求－現有短期借款－超額現金；營授比＝（本行＋他行授信＋本案）／最近一年營收。\n"
            "引用：" + ("、".join(sorted(self.citations)) or "（無）"))

    # ---- 合規與送審 ----
    def compliance_input(self, extra: dict) -> dict:
        self.refresh_generated()
        ci = {
            "case": self.effective_case(), "borrower": self.case_view.get("borrower"),
            "sections": {sid: {"text": s.text, "addresses": s.addresses} for sid, s in self.sections.items() if s.writable},
            "cover_text": self.sections["c0_cover"].text,
            "recorded_findings": self.recorded_findings,
            "review_questions": [{"question_id": q["question_id"], "severity": q["severity"], "answered": bool(q.get("answer"))}
                                 for q in self.review_questions],
            "facts": self.fact_values,
        }
        ci.update(extra)
        return ci

    def unaddressed_warns(self) -> list[str]:
        check = self.latest_check
        if not check:
            return []
        addressed = {a for s in self.sections.values() for a in s.addresses}
        return [w for w in check.get("warns", []) if w not in addressed]

    def unanswered_high(self) -> list[str]:
        return [q["question_id"] for q in self.review_questions if q["severity"] == "high" and not q.get("answer")]

    def submit_problems(self) -> list[str]:
        """F-66 送審關卡：沒有 BLOCK、WARN 都有說明、檢查後沒再改、AI 審查做過且 high 問題都由 RM 回覆。"""
        problems = []
        if self.locked:
            problems.append(f"授信報告目前是「{STATUS_LABELS[self.status]}」，不能再送審")
        check = self.latest_check
        if not check:
            problems.append("還沒有做授信合規檢查（check_credit_compliance）")
        else:
            if check.get("block_count"):
                problems.append("最新一次合規檢查還有 BLOCK：" + "、".join(check.get("blocks", [])))
            missing = self.unaddressed_warns()
            if missing:
                problems.append("這些 WARN 還沒有在報告裡說明（write_section 的 addresses）：" + "、".join(missing))
            if self.edits_since_check:
                problems.append("合規檢查之後報告又被修改過，請重新檢查")
        if not self.review_runs:
            problems.append("還沒有請 AI 審查員審查（request_ai_review）")
        high = self.unanswered_high()
        if high:
            problems.append("AI 審查員的 high 問題還沒由 RM 回覆：" + "、".join(high))
        return problems

    def reviewer_view(self) -> dict:
        """AI 審查員看到的唯讀快照：只有報告段落與各工具結果（facts），沒有撰寫 Agent 的對話與推理（鐵律 14）。"""
        import copy
        self.refresh_generated()
        view = {"report_id": self.report_id, "case": self.effective_case(), "borrower": self.case_view.get("borrower"),
                "sections": {sid: {"title": s.title, "text": s.text} for sid, s in self.sections.items()}}
        for tool, key in VIEW_KEYS.items():
            if tool in self.results:
                view[key] = self.results[tool]
        return copy.deepcopy(view)

    def public(self) -> dict:
        return {
            "kind": self.kind, "proposal_id": self.report_id, "report_id": self.report_id, "case_id": self.case_id,
            "customer_id": self.customer_id, "client_name": self.borrower_name, "advisor_name": self.rm_name,
            "as_of": self.as_of, "created_at": self.created_at,
            "status": self.status, "status_label": STATUS_LABELS[self.status], "locked": self.locked,
            "sections": [s.public() for s in self.sections.values()],
            "plans": {}, "recommended_plan_id": "",
            "compliance_history": self.compliance_history, "revision_round": self.revision_round,
            "unaddressed_warns": self.unaddressed_warns(), "citations": self.citations,
            "fact_sources": self.fact_sources, "review": self.review, "review_history": self.review_history,
            "review_questions": self.review_questions, "case_override": self.case_override,
        }
