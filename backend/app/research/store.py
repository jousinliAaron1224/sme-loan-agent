"""投研的記憶體 store（F-161）：讀 data/research/*.json，報告狀態放記憶體；reset() 回到初始狀態。

- 資料夾預設 data/research，可用環境變數 RESEARCH_DIR 改。
- 市場數據不另存：沿用財管的 WealthStore（data/wealth/market_monthly.json）。
- 新報告依 templates.json 建段落；封面（s0）與附錄（s8）由程式寫（含必要聲明，R-RS08）。
"""
from __future__ import annotations

import copy
import json
import os
import threading
from datetime import datetime
from pathlib import Path
from typing import Any

from ..config import REPO_ROOT
from ..wealth.store import WealthStore, get_wealth_store
from .types import STATUS_LABEL, ComplianceLink, HouseView, Report, Section, ViewItem

RESEARCH_FILES = ("news", "macro", "house_view_prev", "templates", "reports", "policy_research")
MARKET_SOURCE = "data/wealth/market_monthly.json"
MARKET_SOURCE_LABEL = "本行月報酬資料"   # 報告正文與畫面用的名稱（F-373：不寫檔案路徑）


class ResearchError(ValueError):
    """投研引擎的業務錯誤，訊息會回給 Agent 或前端。"""


def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _items(raw: Any) -> list[dict]:
    if isinstance(raw, list):
        return raw
    if isinstance(raw, dict) and isinstance(raw.get("items"), list):
        return raw["items"]
    raise ResearchError("資料格式不對：應該是陣列或含 items 的物件")


# ---------------------------------------------------------------- 程式產生的段落文字
def disclaimer_texts(policy: dict, as_of: str, edition: str = "advisor") -> list[str]:
    rows = list(policy.get("required_disclaimers") or [])
    if edition == "client":
        rows += list(policy.get("client_required_disclaimers") or [])
    return [str(d["text"]).replace("{as_of}", as_of) for d in rows]


def cover_text(report: Report) -> str:
    return (f"編號：{report.report_id}｜{report.title}｜資料基準日：{report.as_of}｜作者：{report.author or '投資研究科'}"
            f"｜狀態：{STATUS_LABEL.get(report.status, report.status)}。"
            "本報告由 AI 輔助撰寫，經研究員審閱、研究主管核定後發布。")


def appendix_text(report: Report, policy: dict, edition: str = "advisor") -> str:
    sigma = policy.get("move_sigma", 2)
    lookback = policy.get("lookback_months", 60)
    parts = [
        # F-373（第五份 4.2、4.5）：報告正文不出現檔案路徑與「示範／模擬／虛構」；資料檔照舊標示虛構（data/research/*.json 的 note）
        f"資料來源：市場數據為{MARKET_SOURCE_LABEL}；新聞與總經數據為本行整理之資料。",
        f"資料基準日：{report.as_of}。",
        "計算方法：期間報酬為月報酬連乘；年化波動為近 12 個月月報酬標準差乘以根號 12；"
        "最大回撤為近 12 個月淨值自前高的最大跌幅；"
        f"顯著變動為本月報酬偏離過去 {lookback} 個月平均超過 {sigma} 個標準差。",
        "本報告僅供參考，不構成投資建議，投資人應自行判斷並承擔投資風險。",
        "本報告由 AI 輔助撰寫，經研究員審閱、研究主管核定後發布。",
    ]
    if edition == "client":
        parts.append("投資一定有風險，基金投資有賺有賠，申購前應詳閱公開說明書。")
    return "".join(parts)


def sections_from_template(template: dict, report: Report, policy: dict) -> list[Section]:
    out = []
    for t in template["sections"]:
        sec = Section(section_id=f"s{t['no']}", no=int(t["no"]), key=t["key"], title=t["title"],
                      has_fact=bool(t.get("has_fact")), has_view=bool(t.get("has_view")),
                      advisor_only=bool(t.get("advisor_only")), by=t.get("by", "agent"),
                      max_chars=t.get("max_chars"), generated=list(t.get("generated") or []))
        if t["key"] == "cover":
            sec.fact_text = cover_text(report)
        elif t["key"] == "appendix":
            sec.fact_text = appendix_text(report, policy)
        out.append(sec)
    return out


def _section_from_dict(d: dict) -> Section:
    keys = Section.__dataclass_fields__
    return Section(**{k: copy.deepcopy(v) for k, v in d.items() if k in keys})


def _house_view_from_dict(d: dict | None) -> HouseView | None:
    if not d:
        return None
    return HouseView(as_of=d["as_of"], prev_report_id=d.get("prev_report_id", ""),
                     updated_by=d.get("updated_by", "agent"),
                     items=[ViewItem(asset_class=i["asset_class"], label=i.get("label", ""),
                                     prev_view=i["prev_view"], view=i["view"], reason=i.get("reason", ""),
                                     evidence=list(i.get("evidence") or [])) for i in d.get("items") or []])


class ResearchStore:
    def __init__(self, data_dir: Path | str):
        self.data_dir = Path(data_dir)
        self.lock = threading.RLock()
        self.reload()

    # ---- 載入 ----
    def reload(self) -> None:
        with self.lock:
            raw: dict[str, Any] = {}
            for name in RESEARCH_FILES:
                path = self.data_dir / f"{name}.json"
                if not path.exists():
                    raise ResearchError(f"找不到投研資料檔 {path}")
                raw[name] = json.loads(path.read_text(encoding="utf-8"))
            self.policy: dict = raw["policy_research"]
            self.as_of: str = str(self.policy.get("as_of") or "2026-11-30")
            self._news = _items(raw["news"])
            self._macro = _items(raw["macro"])
            self._hv_prev: dict = raw["house_view_prev"]
            self._templates = {t["template_id"]: t for t in _items(raw["templates"])}
            self._reports: dict[str, Report] = {}
            for r in _items(raw["reports"]):
                rep = Report(report_id=r["report_id"], kind=r.get("kind", "monthly"), title=r["title"],
                             period=r["period"], as_of=r["as_of"], status=r.get("status", "drafting"),
                             author=r.get("author", ""), author_id=r.get("author_id", ""),
                             created_at=r.get("created_at", ""), updated_at=r.get("updated_at", ""),
                             published_by=r.get("published_by", ""), published_at=r.get("published_at", ""),
                             locked=bool(r.get("locked")), house_view=_house_view_from_dict(r.get("house_view")),
                             compliance=ComplianceLink())
                if r.get("sections"):
                    rep.sections = [_section_from_dict(s) for s in r["sections"]]
                else:
                    rep.sections = sections_from_template(self.template(rep.kind), rep, self.policy)
                self._reports[rep.report_id] = rep

    @property
    def wealth(self) -> WealthStore:
        return get_wealth_store()

    # ---- 報告 ----
    def reports(self) -> list[Report]:
        return sorted(self._reports.values(), key=lambda r: r.period, reverse=True)

    def report(self, report_id: str) -> Report:
        rep = self._reports.get(report_id)
        if rep is None:
            raise KeyError(f"找不到報告 {report_id}")
        return rep

    def create_report(self, as_of: str | None = None, author: str = "", author_id: str = "",
                      kind: str = "monthly") -> Report:
        """＋ 新報告：同一期還沒發布就回現有那份；已發布就拒絕。"""
        as_of = as_of or self.as_of
        period = as_of[:7]
        report_id = f"RS-{period}"
        with self.lock:
            existing = self._reports.get(report_id)
            if existing is not None:
                if existing.status == "published":
                    raise ResearchError(f"{report_id} 已發布，不能重新起草")
                return existing
            y, m = period.split("-")
            rep = Report(report_id=report_id, kind=kind, title=f"{int(y)} 年 {int(m)} 月市場月報", period=period,
                         as_of=as_of, author=author, author_id=author_id, created_at=now_iso(),
                         updated_at=now_iso())
            rep.sections = sections_from_template(self.template(kind), rep, self.policy)
            self._reports[report_id] = rep
            return rep

    def save(self, report: Report) -> Report:
        with self.lock:
            report.updated_at = now_iso()
            self._reports[report.report_id] = report
            return report

    def published_reports(self) -> list[Report]:
        return [r for r in self.reports() if r.status == "published"]

    # ---- 範本、新聞、總經、上月觀點 ----
    def template(self, kind: str = "monthly") -> dict:
        t = self._templates.get(kind)
        if t is None:
            raise ResearchError(f"找不到報告範本 {kind}")
        return copy.deepcopy(t)

    def news(self, date_from: str | None = None, date_to: str | None = None, topic: str | None = None,
             asset_class: str | None = None, ids: list[str] | None = None) -> list[dict]:
        out = []
        for n in self._news:
            if date_from and n["date"] < date_from:
                continue
            if date_to and n["date"] > date_to:
                continue
            if topic and topic not in n.get("topics", []):
                continue
            if asset_class and asset_class not in n.get("asset_classes", []):
                continue
            if ids is not None and n["news_id"] not in ids:
                continue
            out.append(copy.deepcopy(n))
        return out

    def news_item(self, news_id: str) -> dict:
        for n in self._news:
            if n["news_id"] == news_id:
                return copy.deepcopy(n)
        raise KeyError(f"找不到新聞 {news_id}")

    def macro(self) -> list[dict]:
        return copy.deepcopy(self._macro)

    def macro_item(self, indicator_id: str) -> dict:
        for m in self._macro:
            if m["indicator_id"] == indicator_id:
                return copy.deepcopy(m)
        raise KeyError(f"找不到總經指標 {indicator_id}")

    def house_view_prev(self) -> dict:
        return copy.deepcopy(self._hv_prev)

    def initial_house_view(self, as_of: str | None = None) -> HouseView:
        """本月觀點表的起點：上月觀點原樣帶入（prev_view＝view）。"""
        prev = self._hv_prev
        return HouseView(as_of=as_of or self.as_of, prev_report_id=prev.get("report_id", ""),
                         items=[ViewItem(asset_class=i["asset_class"], label=i.get("label", ""),
                                         prev_view=i["view"], view=i["view"], reason=i.get("reason", ""))
                                for i in prev.get("items") or []])

    # ---- 引用 ID ----
    def source_ids(self) -> set[str]:
        """資料檔裡可以引用的 ID：新聞、總經、已發布報告與其段落。"""
        ids = {n["news_id"] for n in self._news} | {m["indicator_id"] for m in self._macro}
        for r in self.published_reports():
            ids.add(r.report_id)
            ids |= {f"{r.report_id}-{s.no:02d}" for s in r.sections}
        return ids

    def source_date(self, source_id: str) -> str | None:
        """新聞日期、總經公布日、報告基準日；不認得回 None。"""
        for n in self._news:
            if n["news_id"] == source_id:
                return n["date"]
        for m in self._macro:
            if m["indicator_id"] == source_id:
                return m["released_on"]
        for r in self._reports.values():
            if source_id == r.report_id or source_id.startswith(r.report_id + "-"):
                return r.as_of
        return None


_STORE: ResearchStore | None = None
_STORE_DIR: Path | None = None


def research_dir() -> Path:
    value = os.getenv("RESEARCH_DIR", "")
    return Path(value) if value.strip() else REPO_ROOT / "data" / "research"


def get_store() -> ResearchStore:
    """全程式共用一份；RESEARCH_DIR 變了就重新載入。"""
    global _STORE, _STORE_DIR
    folder = research_dir()
    if _STORE is None or _STORE_DIR != folder:
        _STORE = ResearchStore(folder)
        _STORE_DIR = folder
    return _STORE


def reset() -> ResearchStore:
    """重置 Demo：丟掉記憶體裡的報告，重新讀 data/research/。"""
    global _STORE, _STORE_DIR
    _STORE = None
    _STORE_DIR = None
    return get_store()
