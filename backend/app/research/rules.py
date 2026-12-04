"""投研規則檢查（F-168，工具 check_research，R-RS01～R-RS10，README 17.4）：純程式，不經模型（T-HN-117）。

回傳格式同 B 的 check_compliance：
{"rule_version", "checked_at", "report_id", "as_of", "edition", "results": [{"rule_id", "title", "severity",
 "status": "pass"|"fail", "message", "evidence", "basis"}], "block_count", "warn_count", "blocks", "warns"}

判斷補充（工程預設，之後要討論）：
- 「Agent 寫的段落」＝by != "program"；封面（s0）、附錄（s8）是程式寫的，不檢查 R-RS01、02、09。
- R-RS01 可追溯的數字＝report.facts 的值＋總經數據＋新聞內文裡的數字＋policy 的數字參數。
- R-RS02 句子以「。！？；」或換行切；只有引用 ID 的片段併回前一句；含 uncited_allowed_phrases（原因待觀察）的句子不用出處。
- R-RS04、R-RS05 命中詞前 negation_window 個字內（同一子句）有否定詞就不算（「本報告不提供目標價」）。
- R-RS05 的詞＝policy_research.certainty_phrases＋財管 policy.banned_phrases（不重複存主清單）。
- R-RS06 只看「跟上月不同」的資產類別：理由要有、證據 ≥ min_evidence_for_change 個且都存在。
  F-375（UIUX 第五份 4.3）：嚴重度降成 INFO（不擋、步驟欄不顯示），判斷邏輯不變；Agent 撰寫時照樣補理由與證據。
- R-RS07 商品不在貨架上 → BLOCK；在貨架上但同段沒有標 RR 或適合的風險屬性 → WARN。
- R-RS09 觀點區的數字要出現在同段事實區，或是觀點區自己引用的事實的值；觀點區引用的 ID 要存在。
- R-RS10 只在 edition="client" 檢查；理專版回 pass（不適用）。
"""
from __future__ import annotations

import re
from datetime import datetime
from typing import Any, Callable

from ..wealth.numbers import collect_facts, extract_numbers, is_traced, untraced_numbers
from .store import ResearchStore, disclaimer_texts, get_store
from .types import ASSET_CLASSES, VIEWS, Report, Section

BLOCK, WARN, INFO = "BLOCK", "WARN", "INFO"

CITATION = re.compile(r"[\[【［]\s*([A-Za-z][A-Za-z0-9_\-]*(?:\s*[、,，;；/]\s*[A-Za-z][A-Za-z0-9_\-]*)*)\s*[\]】］]")
_SPLIT = re.compile(r"(?<=[。！？!?；;])|\n")
_BULLET = re.compile(r"^\s*(?:[•・●○\-–—*]|\d{1,2}[.、)）]|[（(]\d{1,2}[)）])\s*")
_CLAUSE_BREAK = "，。；、,;！？!?\n"
PRODUCT_NAME = re.compile(r"示範(?:(?!示範)[一-鿿A-Za-z0-9 ]){1,24}?(?:基金|ETF)")
PRODUCT_ID = re.compile(r"\bWP-\d{3}\b")


# ---------------------------------------------------------------- 文字小工具
def extract_citations(text: str) -> list[str]:
    """文字裡的引用 ID（照出現順序、不重複）。"""
    out: list[str] = []
    for m in CITATION.finditer(text or ""):
        for part in re.split(r"[、,，;；/]", m.group(1)):
            pid = part.strip()
            if pid and pid not in out:
                out.append(pid)
    return out


def strip_citations(text: str) -> str:
    return CITATION.sub("", text or "")


def split_sentences(text: str) -> list[str]:
    """切句；只有引用 ID 的片段併回前一句；空白與純標點片段丟掉。"""
    out: list[str] = []
    for raw in _SPLIT.split(text or ""):
        seg = _BULLET.sub("", raw.strip()).strip()
        if not seg:
            continue
        bare = re.sub(r"[\s。！？!?；;，,、：:）)（(「」]", "", strip_citations(seg))
        if not bare:
            if out and CITATION.search(seg):
                out[-1] = out[-1] + seg
            continue
        out.append(seg)
    return out


def _negated(text: str, start: int, words: list[str], window: int) -> bool:
    before = text[max(0, start - window):start]
    for ch in _CLAUSE_BREAK:
        if ch in before:
            before = before[before.rindex(ch) + 1:]
    return any(w in before for w in words)


def _context(text: str, start: int, end: int, pad: int = 12) -> str:
    return text[max(0, start - pad):min(len(text), end + pad)]


def find_patterns(text: str, patterns: list[str], negation_words: list[str], window: int,
                  literal: bool = False) -> list[dict]:
    """找命中的樣式（排除前面有否定詞的）；回 [{"pattern", "quote", "context", "index"}]。"""
    hits = []
    seen: list[tuple[int, int]] = []
    for p in patterns:
        rx = re.compile(re.escape(p) if literal else p)
        for m in rx.finditer(text or ""):
            if _negated(text, m.start(), negation_words, window):
                continue
            if any(s <= m.start() and m.end() <= e for s, e in seen):
                continue
            seen.append((m.start(), m.end()))
            hits.append({"pattern": p, "quote": m.group(0), "context": _context(text, m.start(), m.end()),
                         "index": m.start()})
    return hits


# ---------------------------------------------------------------- 檢查情境
class Ctx:
    def __init__(self, report: Report, store: ResearchStore, edition: str):
        self.report = report
        self.store = store
        self.policy = store.policy
        self.edition = edition
        self.sections: list[Section] = list(report.client_sections if edition == "client" else report.sections)
        self.agent_sections = [s for s in self.sections if s.by != "program"]
        self.known_ids = known_ids(report, store)
        self.facts = traceable_facts(report, store)
        hv = report.house_view
        self.view_reasons = [(i.asset_class, i.reason) for i in hv.items] if hv else []
        self.negation = list(self.policy.get("negation_words") or [])
        self.window = int(self.policy.get("negation_window", 6))

    def all_texts(self) -> list[tuple[str, str]]:
        """(位置, 文字)：每段的事實區、觀點區，加觀點表理由。"""
        out = []
        for s in self.sections:
            if s.fact_text:
                out.append((f"{s.section_id}.fact", s.fact_text))
            if s.view_text:
                out.append((f"{s.section_id}.view", s.view_text))
        out += [(f"house_view.{ac}", r) for ac, r in self.view_reasons if r]
        return out


def known_ids(report: Report, store: ResearchStore | None = None) -> set[str]:
    """可以引用的 ID：本報告的 facts＋新聞＋總經＋已發布報告與段落。"""
    store = store or get_store()
    return set(report.facts) | store.source_ids()


def traceable_facts(report: Report, store: ResearchStore | None = None) -> list[float]:
    store = store or get_store()
    news_numbers = [e["value"] for n in store.news() for e in extract_numbers(n["title"] + "。" + n["body"])]
    macro = [{"latest": m["latest"], "previous": m["previous"], "change": m["change"]} for m in store.macro()]
    numeric_policy = {k: v for k, v in store.policy.items() if isinstance(v, (int, float)) and not isinstance(v, bool)}
    numeric_policy["review_questions"] = store.policy.get("review_questions")
    return collect_facts([[f.value for f in report.facts.values()], macro, news_numbers, numeric_policy])


def _r(fail: bool, message_fail: str, message_pass: str, evidence: dict | None = None):
    return fail, (message_fail if fail else message_pass), (evidence or {})


# ---------------------------------------------------------------- 規則
def rule_rs01(ctx: Ctx):
    bad = {}
    for s in ctx.agent_sections:
        miss = untraced_numbers(strip_citations(s.text()), ctx.facts)
        if miss:
            bad[s.section_id] = miss
    for ac, reason in ctx.view_reasons:
        miss = untraced_numbers(strip_citations(reason), ctx.facts)
        if miss:
            bad[f"house_view.{ac}"] = miss
    flat = "；".join(f"{k}：{'、'.join(v)}" for k, v in bad.items())
    return _r(bool(bad), f"有找不到出處的數字（{flat}），請改用工具算出的值或刪除", "數字都能追溯到本報告的 facts",
              {"untraced": bad})


def rule_rs02(ctx: Ctx):
    allowed = list(ctx.policy.get("uncited_allowed_phrases") or [])
    uncited, unknown = [], []
    for s in ctx.agent_sections:
        if not s.fact_text:
            continue
        for sent in split_sentences(s.fact_text):
            ids = extract_citations(sent)
            if not ids:
                if not any(p in sent for p in allowed):
                    uncited.append({"section_id": s.section_id, "sentence": sent})
                continue
            unknown += [{"section_id": s.section_id, "id": i, "sentence": sent} for i in ids if i not in ctx.known_ids]
    parts = []
    if uncited:
        parts.append(f"事實區有 {len(uncited)} 句沒有出處")
    if unknown:
        parts.append(f"引用了不存在的 ID：{'、'.join(sorted({u['id'] for u in unknown}))}")
    return _r(bool(uncited or unknown), "；".join(parts), "事實區每句都有出處，且 ID 都存在",
              {"uncited": uncited, "unknown_ids": unknown})


def rule_rs03(ctx: Ctx):
    as_of = ctx.report.as_of
    cited: list[str] = []
    for _, text in ctx.all_texts():
        cited += [i for i in extract_citations(text) if i not in cited]
    if ctx.report.house_view:
        for it in ctx.report.house_view.items:
            cited += [i for i in it.evidence if i not in cited]
    late = []
    for i in cited:
        f = ctx.report.facts.get(i)
        d = f.as_of if f else ctx.store.source_date(i)
        if d and d[:10] > as_of:
            late.append({"id": i, "date": d})
    mismatch = [{"id": f.fact_id, "as_of": f.as_of} for f in ctx.report.facts.values()
                if f.kind in ("market", "move", "chart", "stress") and f.as_of and f.as_of[:10] != as_of]
    parts = []
    if late:
        parts.append(f"引用了基準日 {as_of} 之後的資料：{'、'.join(x['id'] for x in late)}")
    if mismatch:
        parts.append(f"市場數據基準日跟報告不一致：{'、'.join(x['id'] for x in mismatch[:5])}")
    return _r(bool(late or mismatch), "；".join(parts), f"引用資料都在基準日 {as_of} 以前，市場數據基準日一致",
              {"as_of": as_of, "late": late, "mismatch": mismatch})


def rule_rs04(ctx: Ctx):
    hits = []
    for where, text in ctx.all_texts():
        for h in find_patterns(text, list(ctx.policy.get("forecast_patterns") or []), ctx.negation, ctx.window):
            hits.append({"location": where, **h})
    return _r(bool(hits), f"出現價位或點位預測：{'、'.join(sorted({h['quote'] for h in hits}))}",
              "沒有對個別證券或指數的價位預測", {"hits": hits})


def certainty_phrases(store: ResearchStore) -> list[str]:
    phrases = list(store.policy.get("certainty_phrases") or [])
    for p in store.wealth.policy.get("banned_phrases") or []:
        if p not in phrases:
            phrases.append(p)
    return sorted(phrases, key=len, reverse=True)     # 長的先比，「穩賺不賠」不再另報「穩賺」


def rule_rs05(ctx: Ctx):
    hits = []
    for where, text in ctx.all_texts():
        for h in find_patterns(text, certainty_phrases(ctx.store), ctx.negation, ctx.window, literal=True):
            hits.append({"location": where, **h})
    return _r(bool(hits), f"出現確定性或保證用語：{'、'.join(sorted({h['quote'] for h in hits}))}",
              "沒有確定性與保證用語", {"hits": hits})


def validate_house_view(items: list[dict], known: set[str], policy: dict) -> dict:
    """propose_house_view 寫入前的驗證：資產類別、觀點代碼、證據 ID 要存在（不存在 → 拒絕，ok=False）。

    證據不足（跟上月不同但 < 2 個）不拒絕，留給 R-RS06 BLOCK。
    items：[{"asset_class", "view", "reason", "evidence": [...]}]
    回 {"ok", "errors": [str], "missing_ids": [str], "weak": [asset_class]}（weak 需要 prev_view 才算得出來）。
    """
    errors, missing, weak = [], [], []
    min_ev = int(policy.get("min_evidence_for_change", 2))
    for it in items or []:
        ac = it.get("asset_class")
        if ac not in ASSET_CLASSES:
            errors.append(f"不認得的資產類別 {ac}")
            continue
        if it.get("view") not in VIEWS:
            errors.append(f"{ac} 的觀點 {it.get('view')} 不是 {'／'.join(VIEWS)}")
        bad = [e for e in it.get("evidence") or [] if e not in known]
        if bad:
            missing += [e for e in bad if e not in missing]
            errors.append(f"{ac} 的證據 ID 不存在：{'、'.join(bad)}")
        prev = it.get("prev_view")
        if prev and prev != it.get("view") and len(it.get("evidence") or []) < min_ev:
            weak.append(ac)
    return {"ok": not errors, "errors": errors, "missing_ids": missing, "weak": weak}


def rule_rs06(ctx: Ctx):
    hv = ctx.report.house_view
    if hv is None:
        return _r(False, "", "尚未產生觀點表", {"changed": []})
    min_ev = int(ctx.policy.get("min_evidence_for_change", 2))
    problems, changed = [], []
    for it in hv.items:
        if not it.changed:
            continue
        changed.append(it.asset_class)
        missing = [e for e in it.evidence if e not in ctx.known_ids]
        valid = [e for e in it.evidence if e in ctx.known_ids]
        issue = []
        if not it.reason.strip():
            issue.append("沒有理由")
        if len(valid) < min_ev:
            issue.append(f"證據 {len(valid)} 個（至少 {min_ev} 個）")
        if missing:
            issue.append(f"證據 ID 不存在：{'、'.join(missing)}")
        if issue:
            problems.append({"asset_class": it.asset_class, "label": it.label, "prev_view": it.prev_view,
                             "view": it.view, "evidence": list(it.evidence), "issues": issue})
    msg = "；".join(f"{p['label'] or p['asset_class']}{'、'.join(p['issues'])}" for p in problems)
    return _r(bool(problems), f"觀點變更的根據不足：{msg}", "觀點變更都有理由與足夠證據",
              {"changed": changed, "min_evidence": min_ev, "problems": problems})


def _shelf(store: ResearchStore) -> list[dict]:
    return store.wealth.products()


def product_mentions(text: str, shelf: list[dict]) -> tuple[list[dict], list[str]]:
    """回 (貨架上的商品, 不在貨架上的名稱或代號)。"""
    by_id = {p["product_id"]: p for p in shelf}
    names = [(p["name"].replace(" ", ""), p) for p in shelf]
    found: dict[str, dict] = {}
    off: list[str] = []
    for m in PRODUCT_ID.finditer(text):
        pid = m.group(0)
        if pid in by_id:
            found[pid] = by_id[pid]
        elif pid not in off:
            off.append(pid)
    for m in PRODUCT_NAME.finditer(text):
        raw = m.group(0).strip()
        key = raw.replace(" ", "")
        hit = next((p for n, p in names if n == key or n.startswith(key)), None)
        if hit is None:
            # 前面多抓了字（例如「加碼示範全球…」不會，但「示範」後接說明文字時）：試著找包含的貨架名
            hit = next((p for n, p in names if n in key), None)
        if hit:
            found[hit["product_id"]] = hit
        elif raw not in off:
            off.append(raw)
    return list(found.values()), off


def rule_rs07(ctx: Ctx):
    shelf = _shelf(ctx.store)
    limits = ctx.store.wealth.policy.get("risk_limits") or {}
    off_shelf, missing_label = [], []
    for s in ctx.sections:
        text = s.text()
        if not text:
            continue
        on, off = product_mentions(text, shelf)
        off_shelf += [{"section_id": s.section_id, "name": o} for o in off]
        for p in on:
            rr = p.get("rr")
            if rr is None:
                continue
            profiles = [k for k, v in limits.items() if int(v) >= int(rr)]
            has_rr = re.search(rf"RR\s*{int(rr)}(?!\d)", text) is not None
            has_profile = any(k in text for k in profiles)
            if not (has_rr and has_profile):
                missing_label.append({"section_id": s.section_id, "product_id": p["product_id"], "name": p["name"],
                                      "rr": rr, "suitable_profiles": profiles, "has_rr": has_rr,
                                      "has_profile": has_profile})
    severity = BLOCK if off_shelf else WARN
    parts = []
    if off_shelf:
        parts.append(f"提到不在貨架上的商品：{'、'.join(sorted({o['name'] for o in off_shelf}))}")
    if missing_label:
        parts.append(f"商品沒有標 RR 或適合的風險屬性：{'、'.join(sorted({m['product_id'] for m in missing_label}))}")
    fail = bool(off_shelf or missing_label)
    return fail, ("；".join(parts) if fail else "提到的商品都在貨架上，並標了 RR 與適合的風險屬性"), \
        {"off_shelf": off_shelf, "missing_label": missing_label, "severity": severity}


def rule_rs08(ctx: Ctx):
    full = "\n".join(s.text() for s in ctx.sections)
    required = disclaimer_texts(ctx.policy, ctx.report.as_of, ctx.edition)
    missing = [t for t in required if t not in full]
    return _r(bool(missing), f"缺少必要聲明：{'；'.join(missing)}", "必要聲明都在", {"required": required, "missing": missing})


def rule_rs09(ctx: Ctx):
    unknown, new_numbers = [], {}
    for s in ctx.agent_sections:
        if not s.view_text:
            continue
        ids = extract_citations(s.view_text)
        unknown += [{"section_id": s.section_id, "id": i} for i in ids if i not in ctx.known_ids]
        allowed = [e["value"] for e in extract_numbers(strip_citations(s.fact_text))]
        allowed += collect_facts([ctx.report.facts[i].value for i in ids if i in ctx.report.facts])
        miss = []
        for e in extract_numbers(strip_citations(s.view_text)):
            if not is_traced(e, allowed) and e["raw"] not in miss:
                miss.append(e["raw"])
        if miss:
            new_numbers[s.section_id] = miss
    parts = []
    if unknown:
        parts.append(f"觀點區引用了不存在的 ID：{'、'.join(sorted({u['id'] for u in unknown}))}")
    if new_numbers:
        parts.append("觀點區出現事實區沒有的數字：" + "；".join(f"{k}：{'、'.join(v)}" for k, v in new_numbers.items()))
    return _r(bool(unknown or new_numbers), "；".join(parts), "觀點區沒有新數字，引用的 ID 都存在",
              {"unknown_ids": unknown, "new_numbers": new_numbers})


def rule_rs10(ctx: Ctx):
    if ctx.edition != "client":
        return _r(False, "", "理專版不適用（只檢查客戶版）", {"applicable": False})
    if not ctx.sections:
        return _r(True, "尚未產生客戶版", "", {"applicable": True, "empty": True})
    max_chars = int(ctx.policy.get("client_max_sentence_chars", 80))
    advisor_only = [s.section_id for s in ctx.sections if s.advisor_only or s.key == "talking_points"]
    internal = []
    for where, text in ctx.all_texts():
        for p in ctx.policy.get("internal_phrases") or []:
            if p in text:
                internal.append({"location": where, "phrase": p})
    long_sents = []
    for s in ctx.agent_sections:
        for sent in split_sentences(s.text()):
            n = len(strip_citations(sent))
            if n > max_chars:
                long_sents.append({"section_id": s.section_id, "chars": n, "sentence": sent})
    parts = []
    if advisor_only:
        parts.append(f"客戶版不能有理專面談重點（{'、'.join(advisor_only)}）")
    if internal:
        parts.append(f"有內部用語：{'、'.join(sorted({i['phrase'] for i in internal}))}")
    if long_sents:
        parts.append(f"{len(long_sents)} 句超過 {max_chars} 字，請改短、改白話")
    return _r(bool(parts), "；".join(parts), "客戶版沒有話術段、內部用語，句子長度合宜",
              {"applicable": True, "advisor_only_sections": advisor_only, "internal": internal,
               "long_sentences": long_sents, "max_chars": max_chars})


# rule_id → (標題, 嚴重度, 依據, 函式)；R-RS07 的嚴重度依結果（不在貨架 BLOCK、沒標示 WARN）
RULES: dict[str, tuple[str, str, list[str], Callable[[Ctx], tuple[bool, str, dict]]]] = {
    "R-RS01": ("數字都能追溯到 facts", BLOCK, ["鐵律 8", "鐵律 25"], rule_rs01),
    "R-RS02": ("事實區每句都有出處", BLOCK, ["鐵律 25"], rule_rs02),
    "R-RS03": ("引用資料不晚於基準日、市場數據基準日一致", BLOCK, ["示範內規"], rule_rs03),
    "R-RS04": ("不做價位或點位預測", BLOCK, ["鐵律 26", "示範內規"], rule_rs04),
    "R-RS05": ("不用確定性與保證用語", BLOCK, ["鐵律 26", "KB-POL-04"], rule_rs05),
    "R-RS06": ("觀點變更有理由與至少 2 個證據", INFO, ["示範內規"], rule_rs06),
    "R-RS07": ("提到的商品在貨架上並標 RR 與適合的風險屬性", BLOCK, ["KB-POL-02"], rule_rs07),
    "R-RS08": ("必要聲明", BLOCK, ["示範內規"], rule_rs08),
    "R-RS09": ("觀點區不引用不存在的事實、不出現新數字", BLOCK, ["鐵律 25"], rule_rs09),
    "R-RS10": ("客戶版沒有話術與內部用語、句子白話", WARN, ["KB-POL-04"], rule_rs10),
}


def check_research(report: Report, store: ResearchStore | None = None, edition: str = "advisor",
                   checked_at: str | None = None) -> dict:
    """跑 R-RS01～R-RS10。edition＝advisor（理專版 sections）或 client（客戶版 client_sections）。"""
    store = store or get_store()
    if edition not in ("advisor", "client"):
        raise ValueError(f"edition 只能是 advisor 或 client，收到 {edition}")
    ctx = Ctx(report, store, edition)
    results: list[dict[str, Any]] = []
    for rule_id, (title, severity, basis, fn) in RULES.items():
        fail, message, evidence = fn(ctx)
        sev = evidence.pop("severity", severity) if rule_id == "R-RS07" else severity
        if rule_id == "R-RS07" and not fail:
            sev = severity
        results.append({"rule_id": rule_id, "title": title, "severity": sev,
                        "status": "fail" if fail else "pass", "message": message, "evidence": evidence,
                        "basis": list(basis)})
    blocks = [r["rule_id"] for r in results if r["status"] == "fail" and r["severity"] == BLOCK]
    warns = [r["rule_id"] for r in results if r["status"] == "fail" and r["severity"] == WARN]
    return {
        "rule_version": store.policy.get("version"),
        "checked_at": checked_at or datetime.now().astimezone().isoformat(timespec="seconds"),
        "report_id": report.report_id, "as_of": report.as_of, "edition": edition,
        "results": results, "block_count": len(blocks), "warn_count": len(warns), "blocks": blocks, "warns": warns,
    }
