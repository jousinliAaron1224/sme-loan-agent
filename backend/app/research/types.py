"""流程 E 介面約定（README 第 17 節；子代理只能「加」欄位，不能改名或刪除）。

狀態放在模組層級的記憶體 store（research/store.py），按「重置 Demo」回到 data/research/ 的初始狀態。
API 回應一律用各 dataclass 的 `public()`（dict），欄位名跟 frontend/src/research/types.ts 對齊。

──── 引用 ID（事實區每句要有，格式 `[ID]`，多個可寫 `[ID1][ID2]` 或 `[ID1、ID2]`）────
D-<序列>-<指標>   市場快照：指標 1M／3M／YTD／1Y／VOL／MDD／RANK，例如 D-GL_IG-1M、D-USDTWD-YTD
MV-01…           顯著變動（detect_moves）
CH-<名稱>         圖表（make_chart），例如 CH-RETURNS
ST-<情境>         風險情境（risk_scenarios），例如 ST-H2022、ST-S-EQ30
N-11-01…         新聞（data/research/news.json）
MC-01…           總經（data/research/macro.json）
RS-2026-10…      已發布的報告（含段落 RS-2026-10-05）

──── 函式（E2 照這些名字呼叫）────
research/store.py
    get_store() -> ResearchStore ; reset() -> ResearchStore   # 重新載入 data/research/（重置 Demo 用）
    ResearchStore.reports() -> list[Report] ; .report(report_id) -> Report（找不到 KeyError）
    ResearchStore.create_report(as_of="2026-11-30", author="", author_id="", kind="monthly") -> Report
    ResearchStore.save(report) ; .news(...) ; .news_item(id) ; .macro() ; .macro_item(id)
    ResearchStore.house_view_prev() -> dict ; .template(kind) ; .policy ; .wealth ; .as_of ; .source_date(id)
research/snapshot.py   get_market_snapshot(as_of=None, store=None) -> dict ; risk_scenarios(store=None) -> dict
research/moves.py      detect_moves(as_of=None, store=None) -> dict ; zscore_moves(...) ; combo_signals(...)
research/charts.py     make_chart(preset, as_of=None, store=None, series_ids=None, title=None) -> ChartSpec
research/rules.py      check_research(report, store=None, edition="advisor") -> dict（同 B 的 check_compliance）
                       validate_house_view(items, known_ids, policy) -> {"ok", "errors", "missing_ids"}
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

SEVERITIES = ("BLOCK", "WARN", "INFO")
REPORT_STATUS = ("drafting", "reviewing", "pending_compliance", "pending_publish", "published")
STATUS_LABEL = {"drafting": "起草中", "reviewing": "審稿中", "pending_compliance": "待法遵",
                "pending_publish": "待發布", "published": "已發布"}
VIEWS = ("overweight", "neutral", "underweight")
VIEW_LABEL = {"overweight": "加碼", "neutral": "中立", "underweight": "減碼"}
ASSET_CLASSES = ("tw_equity", "us_equity", "em_equity", "ig_bond", "hy_bond", "usd")
ASSET_LABEL = {"tw_equity": "台股", "us_equity": "美股", "em_equity": "新興股", "ig_bond": "投資等級債",
               "hy_bond": "非投資等級債", "usd": "美元"}
EDITIONS = ("advisor", "client")                       # 理專版、客戶版
FACT_KINDS = ("market", "move", "chart", "stress", "news", "macro", "calc")
REVIEW_SEVERITIES = ("high", "medium", "low")
REVIEW_STATUS = ("open", "replied", "resolved")
COMPLIANCE_STATUS = ("not_submitted", "submitted", "signed")
SECTION_BY = ("program", "agent", "human")


@dataclass
class Fact:
    """可被引用、可被數字追溯的一筆事實（工具結果）。"""
    fact_id: str                 # D-GL_IG-1M、MV-01、CH-RETURNS、ST-H2022、N-11-03、MC-01
    kind: str                    # FACT_KINDS
    label: str                   # 「示範全球投資等級債指數 1 個月報酬」
    value: Any                   # 數字（報酬用小數 0.0333）、dict 或 list
    unit: str = ""               # pct（小數，顯示 ×100）／sigma／pt／text…
    as_of: str = ""              # 資料基準日或公布日（R-RS03 用）
    source: str = ""             # 資料檔或工具名
    method: str = ""             # 算法（hover 顯示）
    series_id: str | None = None

    def public(self) -> dict:
        return asdict(self)


@dataclass
class Move:
    """顯著變動（F-163）。kind=sigma：單一指數；kind=combo：組合訊號。"""
    move_id: str                 # MV-01
    kind: str                    # sigma / combo
    label: str                   # 「示範多重資產指數 +5.60%（+2.25σ）」
    series_ids: list[str]
    direction: str               # up / down / mixed
    return_1m: float | None = None    # sigma：本月報酬（小數）
    z: float | None = None            # sigma：(本月 − 平均) ÷ 標準差
    mean: float | None = None
    std: float | None = None
    threshold: float | None = None    # sigma：門檻 σ；combo：報酬門檻
    signal_id: str | None = None      # combo：CS-01…
    returns: dict[str, float] = field(default_factory=dict)   # combo：各序列本月報酬
    fact_ids: list[str] = field(default_factory=list)          # 相關的 D- 事實 ID

    def public(self) -> dict:
        return asdict(self)


@dataclass
class ChartSpec:
    """圖表規格（F-165）；前端用 SVG 畫。數值是小數（unit=pct 時顯示 ×100）。"""
    chart_id: str                # CH-RETURNS
    chart_type: str              # bar / grouped_bar / line
    title: str
    categories: list[str]        # x 軸（指數名稱或月份）
    series: list[dict]           # [{"key": "1M", "name": "1 個月", "values": [float|None, ...]}]
    unit: str = "pct"
    source: str = ""
    as_of: str = ""
    note: str = ""
    fact_ids: list[str] = field(default_factory=list)

    def public(self) -> dict:
        return asdict(self)


@dataclass
class ViewItem:
    asset_class: str             # ASSET_CLASSES
    label: str
    prev_view: str               # 上月 VIEWS
    view: str                    # 本月 VIEWS
    reason: str = ""
    evidence: list[str] = field(default_factory=list)   # 證據 ID（N-、MC-、D-、MV-…）

    @property
    def changed(self) -> bool:
        return self.view != self.prev_view

    def public(self) -> dict:
        return {**asdict(self), "changed": self.changed, "view_label": VIEW_LABEL.get(self.view, self.view),
                "prev_view_label": VIEW_LABEL.get(self.prev_view, self.prev_view)}


@dataclass
class HouseView:
    as_of: str
    prev_report_id: str          # RS-2026-10
    items: list[ViewItem] = field(default_factory=list)
    updated_by: str = "agent"    # agent / human

    def item(self, asset_class: str) -> ViewItem | None:
        return next((i for i in self.items if i.asset_class == asset_class), None)

    def public(self) -> dict:
        return {"as_of": self.as_of, "prev_report_id": self.prev_report_id, "updated_by": self.updated_by,
                "items": [i.public() for i in self.items],
                "changed_count": sum(1 for i in self.items if i.changed)}


@dataclass
class Section:
    """報告段落：事實區（fact_text，每句要有出處）＋研究員觀點區（view_text）。"""
    section_id: str              # s0～s8（s8＝附錄）
    no: int
    key: str                     # cover / highlights / market_review / macro_events / moves / house_view /
                                 # risk_scenarios / talking_points / appendix
    title: str
    fact_text: str = ""
    view_text: str = ""
    has_fact: bool = True
    has_view: bool = True
    advisor_only: bool = False   # 第 7 段（理專面談重點）只在理專版
    by: str = "agent"            # SECTION_BY：最後是誰寫的
    max_chars: int | None = None
    generated: list[str] = field(default_factory=list)    # 程式產生的表或圖（範本的 generated）
    chart_ids: list[str] = field(default_factory=list)
    version: int = 0             # 每次改寫 +1
    updated_at: str = ""

    def text(self) -> str:
        return "\n".join(t for t in (self.fact_text, self.view_text) if t)

    def public(self, report_id: str = "") -> dict:
        d = asdict(self)
        d["kb_id"] = f"{report_id}-{self.no:02d}" if report_id else ""
        d["chars"] = len(self.fact_text) + len(self.view_text)
        return d


@dataclass
class ReviewQuestion:
    """AI 審稿員的問題（F-169）。"""
    q_id: str                    # RQ-01
    severity: str                # high / medium / low
    section_id: str
    question: str
    evidence: list[str] = field(default_factory=list)
    status: str = "open"         # REVIEW_STATUS
    reply: str = ""

    def public(self) -> dict:
        return asdict(self)


@dataclass
class ComplianceLink:
    """客戶版送流程 C 的狀態（F-170）。"""
    case_id: str = ""            # CP-0xx
    status: str = "not_submitted"   # COMPLIANCE_STATUS
    conclusion: str = ""         # approve / conditional / reject（C 的 CONCLUSIONS）
    signed_at: str = ""
    revised: bool = False        # 法遵修改後同意 → 客戶版已換成修訂稿

    def public(self) -> dict:
        return asdict(self)


@dataclass
class Report:
    report_id: str               # RS-2026-11
    kind: str                    # monthly（P1 加 theme）
    title: str
    period: str                  # 2026-11
    as_of: str                   # 2026-11-30
    status: str = "drafting"     # REPORT_STATUS
    author: str = ""
    author_id: str = ""
    created_at: str = ""
    updated_at: str = ""
    sections: list[Section] = field(default_factory=list)          # 理專版
    client_sections: list[Section] = field(default_factory=list)   # 客戶版（產生前是空的）
    house_view: HouseView | None = None
    facts: dict[str, Fact] = field(default_factory=dict)            # fact_id → Fact
    moves: list[Move] = field(default_factory=list)
    charts: list[ChartSpec] = field(default_factory=list)
    last_check: dict | None = None      # 最近一次 check_research 的結果
    check_rounds: int = 0
    review_questions: list[ReviewQuestion] = field(default_factory=list)
    compliance: ComplianceLink = field(default_factory=ComplianceLink)
    published_by: str = ""
    published_at: str = ""
    locked: bool = False
    session_id: str = ""

    # ---- 小工具 ----
    def section(self, section_id_or_key: str, edition: str = "advisor") -> Section | None:
        rows = self.client_sections if edition == "client" else self.sections
        return next((s for s in rows if section_id_or_key in (s.section_id, s.key)), None)

    def add_facts(self, facts: list[Fact]) -> None:
        for f in facts:
            self.facts[f.fact_id] = f

    def open_high(self) -> int:
        return sum(1 for q in self.review_questions if q.severity == "high" and q.status != "resolved")

    def public(self) -> dict:
        check = self.last_check or {}
        return {
            "report_id": self.report_id, "kind": self.kind, "title": self.title, "period": self.period,
            "as_of": self.as_of, "status": self.status, "status_label": STATUS_LABEL.get(self.status, self.status),
            "author": self.author, "author_id": self.author_id,
            "created_at": self.created_at, "updated_at": self.updated_at,
            "sections": [s.public(self.report_id) for s in self.sections],
            "client_sections": [s.public(self.report_id) for s in self.client_sections],
            "house_view": self.house_view.public() if self.house_view else None,
            "facts": {k: f.public() for k, f in self.facts.items()},
            "moves": [m.public() for m in self.moves],
            "charts": [c.public() for c in self.charts],
            "last_check": self.last_check, "check_rounds": self.check_rounds,
            "block_count": int(check.get("block_count") or 0), "warn_count": int(check.get("warn_count") or 0),
            "review_questions": [q.public() for q in self.review_questions],
            "open_high": self.open_high(),
            "compliance": self.compliance.public(),
            "published_by": self.published_by, "published_at": self.published_at,
            "locked": self.locked, "session_id": self.session_id,
        }

    def summary(self) -> dict:
        """報告清單用（左欄）。"""
        return {"report_id": self.report_id, "kind": self.kind, "title": self.title, "period": self.period,
                "as_of": self.as_of, "status": self.status,
                "status_label": STATUS_LABEL.get(self.status, self.status),
                "author": self.author, "updated_at": self.updated_at, "locked": self.locked}
