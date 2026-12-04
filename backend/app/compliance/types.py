"""流程 C 介面約定（README 第 15 節；子代理只能「加」欄位，不能改名或刪除）。

狀態放在模組層級的記憶體 store（`compliance/store.py`，子代理 ②），按「重置 Demo」回到 `data/compliance/` 的初始狀態。
API 回應一律用各 dataclass 的 `public()`（dict），欄位名跟 frontend/src/compliance/types.ts 一致。

──── 子代理 ② 提供的函式（③ 照這些名字呼叫；合併時對齊）────
compliance/store.py
    get_store() -> ComplianceStore          # 單例；reset() 重新載入 data/compliance/
    ComplianceStore.cases() -> list[ReviewCase]
    ComplianceStore.case(case_id) -> ReviewCase                     # 找不到 KeyError
    ComplianceStore.create_case(title, doc_type, submitter_dept, purpose, *, pages=None, text=None,
                                file_id=None, source_workflow="manual") -> ReviewCase   # 編號 CP-0xx 接續
    ComplianceStore.add_version(case_id, pages: list[str], source: str, note="", file_id=None) -> Version
    ComplianceStore.reg_updates() -> list[RegUpdate];  .reg(reg_id) -> RegUpdate
    ComplianceStore.add_reg(source, title, full_text, date=None, url="") -> RegUpdate   # 編號 RF-0x 接續
    ComplianceStore.obligation_registry() -> list[dict]   # data/compliance/obligations.json
    ComplianceStore.policy -> dict                          # policy_compliance.json
    ComplianceStore.departments -> list[str]
    ComplianceStore.notices -> list[Notice];  .add_notice(notice) ; .reset()
compliance/extract.py
    extract_pdf(path) -> list[str]                          # pypdf 逐頁文字（頁碼＝索引＋1）
    extract_docx(path) -> list[str]                         # P1
    split_text(text) -> list[str]                           # 貼上的文字 → 一頁（或依「\f」分頁）
    sample_pages(case_id) -> list[str]                      # data/compliance/samples 的範例（PDF 抽文字；圖片讀 fixture）
compliance/products.py
    classify_document(pages, shelf) -> {"doc_type", "product_ids", "mentions", "by": "rule"|"ai"|None}
    check_product_facts(pages, product_ids, mentions, shelf) -> list[RuleResult]   # R-CP08、R-CP09
compliance/rules.py
    run_ad_rules(pages, doc_type, products, policy, banned_phrases) -> list[RuleResult]  # R-CP01～15（R-CP10 P1）
    normalize(text) -> str ; find_quote(pages, quote) -> (page, original_quote) | None
    required_warnings_check(pages, doc_type, products, policy) -> list[{"text", "ok": bool, "rule_id"}]
compliance/opinion.py
    recheck_suggestion(case, finding, suggestion) -> {"status": "ok"|"fail", "rules": [rule_id...], "pages": list[str]}
    suggest_conclusion(findings) -> "approve"|"conditional"|"reject"   # F-109 判斷表
    apply_revisions(pages, findings) -> list[str]           # 採納／自己改的套回 → 新版本文字
    diff_versions(a_pages, b_pages) -> list[{"page", "ops": [{"op": "equal"|"insert"|"delete"|"replace", "a", "b"}]}]

RuleResult（dict）＝ A／B 的規則格式＋page、quote：
    {"rule_id", "severity": "BLOCK"|"WARN"|"INFO", "message", "evidence", "basis": [KB 段落 ID], "page": int, "quote": 原始文字}

──── 串流事件（README 15.8.3；NDJSON 一行一個，跟 /api/chat 同一條串流）────
{"type": "review_progress", "step": 1..7, "label": "擷取文字", "done": bool}         # C1 七步、C2 六步
{"type": "finding_added", "finding": Finding.public()}
{"type": "finding_updated", "finding": Finding.public()}
{"type": "opinion_updated", "case": ReviewCase.public()}
{"type": "obligations_updated", "reg": RegUpdate.public()}
{"type": "coverage_updated", "reg": RegUpdate.public()}
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

SEVERITIES = ("BLOCK", "WARN", "INFO")
AI_CATEGORIES = ("misleading", "implied_guarantee", "unfair_comparison", "edu_promotion", "vulnerable_target", "other")
DOC_TYPES = ("fund", "credit_card", "deposit", "fx", "insurance", "brand", "other")   # 基金、信用卡、存款、外幣、保險、一般形象、其他
CASE_STATUS = ("pending", "ai_done", "awaiting_sign", "signed")      # 待審、AI 初審完成、待核決、已核決
CONCLUSIONS = ("approve", "conditional", "reject")                 # 同意、修改後同意、不同意
CONCLUSION_LABEL = {"approve": "同意", "conditional": "修改後同意", "reject": "不同意"}
DECISIONS = ("pending", "accept", "edit", "reject")                # 未處理、採納、自己改、不採納（要理由）
COVERAGE = ("covered", "partial", "missing")                       # 已涵蓋、部分涵蓋、未涵蓋


@dataclass
class Version:
    no: int                      # 1, 2, 3…
    source: str                  # upload / paste / revise / sample
    pages: list[str]
    created_at: str
    note: str = ""
    file_id: str | None = None

    def public(self) -> dict:
        return asdict(self)


@dataclass
class Finding:
    finding_id: str              # F-CP001-03
    source: str                  # rule / ai / rule+ai
    severity: str                # BLOCK / WARN / INFO（AI 最高 BLOCK 候選，卡片標「AI 判讀」）
    page: int
    quote: str                   # 送審文件裡真的有的原文（原始文字，前端拿去標色）
    message: str                 # 一句話
    basis: list[str] = field(default_factory=list)   # KB 段落 ID
    rule_id: str | None = None
    category: str | None = None  # AI 的類別（AI_CATEGORIES）
    explanation: str = ""        # 看依據時才展開的說明
    suggestion: str = ""         # 建議改法（可直接替換 quote）
    recheck: dict[str, Any] = field(default_factory=dict)   # {"status": "ok"|"fail", "rules": [...]}
    decision: str = "pending"    # DECISIONS
    decision_text: str = ""      # 自己改的文字
    reason: str = ""             # 不採納的理由（必填）
    version: int = 1             # 在哪一版發現的

    def public(self) -> dict:
        return asdict(self)


@dataclass
class Opinion:
    suggested: str | None = None          # 程式算的建議結論（CONCLUSIONS）
    chosen: str | None = None             # 法遵人員選的
    comment: str = ""                     # 法遵人員的意見（選的跟建議不同時必填）
    summary: str = ""                     # AI 摘要 2～3 句（僅供參考）
    block_count: int = 0
    warn_count: int = 0
    reviewer: str = ""                    # 法遵專員
    signed_by: str = ""                   # 法遵主管
    signed_at: str = ""

    def public(self) -> dict:
        return {**asdict(self), "suggested_label": CONCLUSION_LABEL.get(self.suggested or "", ""),
                "chosen_label": CONCLUSION_LABEL.get(self.chosen or "", "")}


@dataclass
class ReviewCase:
    case_id: str                 # CP-001
    title: str
    doc_type: str                # DOC_TYPES
    submitter_dept: str
    purpose: str                 # DM / 海報 / 社群 / 話術稿 / 其他
    submitted_on: str
    file: str = ""               # data/compliance/samples/ 的檔名或上傳的 file_id
    file_kind: str = "text"      # pdf / image / text
    status: str = "pending"      # CASE_STATUS
    source_workflow: str = "manual"
    doc_type_by: str = "rule"    # rule / ai / manual
    products: list[str] = field(default_factory=list)          # 辨識出的貨架商品 ID（WP-004…）
    versions: list[Version] = field(default_factory=list)
    findings: list[Finding] = field(default_factory=list)
    unverified: list[dict] = field(default_factory=list)       # 驗不過的 AI 意見 {quote, explanation, error}
    warnings_check: list[dict] = field(default_factory=list)   # 必要警語 ✓／✗
    product_check: list[dict] = field(default_factory=list)    # {product_id, field, doc_value, shelf_value, ok}
    opinion: Opinion = field(default_factory=Opinion)
    locked: bool = False
    session_id: str = ""         # 最近一次「AI 初審」的 session

    def current(self) -> Version | None:
        return self.versions[-1] if self.versions else None

    def public(self) -> dict:
        d = asdict(self)
        d["opinion"] = self.opinion.public()
        d["version_no"] = self.current().no if self.versions else 0
        d["block_count"] = sum(1 for f in self.findings if f.severity == "BLOCK" and f.decision != "reject")
        d["warn_count"] = sum(1 for f in self.findings if f.severity == "WARN" and f.decision != "reject")
        d["handled"] = sum(1 for f in self.findings if f.decision != "pending")
        return d


@dataclass
class Obligation:
    ob_id: str                   # OB-RF01-01
    reg_id: str
    article: str                 # 條號，例如「第 5 條第 2 項」「三、(二)」
    quote: str                   # 法規原文片段（程式驗證存在）
    summary: str                 # 本行要做到的事（一句）
    candidates: list[str] = field(default_factory=list)   # find_related_policies 召回的內規段落 ID
    policy_refs: list[str] = field(default_factory=list)  # 判斷時引用的內規段落 ID（必在 candidates 內）
    coverage: str | None = None  # COVERAGE
    reason: str = ""
    owner_dept: str = ""
    amendment: dict[str, str] = field(default_factory=dict)   # {"original", "proposed", "added"}
    edited_by_human: bool = False

    def public(self) -> dict:
        return asdict(self)


@dataclass
class RegUpdate:
    reg_id: str                  # RF-01
    source: str                  # 金管會／公會／草案預告／函令／裁罰／新聞稿
    title: str
    date: str
    full_text: str
    url: str = ""
    is_mock: bool = True
    status: str = "new"          # new / analyzed / noticed
    impact: str | None = None    # 高／中／低（程式依未涵蓋數算；分析前 None＝「未分析」）
    obligations: list[Obligation] = field(default_factory=list)
    affected_products: list[dict] = field(default_factory=list)   # {product_id, name, reason}
    summary: str = ""            # AI 2～3 句重點（每句附條號）
    session_id: str = ""

    def public(self) -> dict:
        d = asdict(self)
        cov = [o.coverage for o in self.obligations]
        d["coverage_stats"] = {c: cov.count(c) for c in COVERAGE}
        return d


@dataclass
class Notice:
    notice_id: str               # RN-RF01-01
    reg_id: str
    title: str
    created_at: str
    officer: str = ""
    signed_by: str = ""
    items: list[dict] = field(default_factory=list)   # {dept, due, ob_ids: [...]}

    def public(self) -> dict:
        return asdict(self)
