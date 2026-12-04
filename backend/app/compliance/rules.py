"""廣告規則檢查器（F-105，R-CP01～R-CP15，README 15.5）：純程式判斷，不經模型（T-HN-077）。

這個檔案**不 import LLM 閘道或任何模型 SDK**。參數一律從 policy（data/compliance/policy_compliance.json）讀；
禁用語主清單只在 data/wealth/policy.json 的 banned_phrases（由呼叫端傳進 banned_phrases），
這裡只合併 policy["ad_extra_phrases"] 的廣告專用額外用語，不複製主清單。

做法（10.3）：每頁先正規化（全半形、空白、換行；text.NText），在正規化文字上比對，回傳**原始**文字片段
（quote）與頁碼（page，1 起算）。RuleResult 格式見 catalog.py。

- run_ad_rules：R-CP01～R-CP07、R-CP11～R-CP15（R-CP10 字級是 P1）。R-CP08、R-CP09 在 products.check_product_facts
  （工具 check_product_facts），預設不在這裡重複；要一次跑全部（複檢）用 run_all_rules。
- 否定用法不算（「不保證獲利」「並非無風險」）。較短的詞被較長的詞包住時只報長的。
- 缺東西的規則（R-CP03／04／11／12／13）scope＝"document"：quote 是標記位置（R-CP04 用商品名稱，
  其他用文件最後一行），建議改法＝標記文字＋補上的警語。

policy_compliance.json 讀的 key（缺的用括號裡的預設）：
  ad_extra_phrases: {"banned"|"禁用": [...], "need_source"|"需附出處": [...]}（[]、[]）
  required_warnings: {群組: [str | {"text", "alternatives"?, "rule_id"?, "id"?}]} 或
                     [{"group"|"doc_type", "text", ...}]；群組 fund→R-CP03、fund_capital_distribution／
                     fund_high_yield→R-CP04、credit_card→R-CP12、fx→R-CP13（中文別名見 GROUP_ALIASES）
  risk_sentence_patterns（RISK_PATTERNS）、perf_requirements: {"period", "source", "basis": [regex]}（PERF_REQ）、
  source_patterns／date_patterns（R-CP02 的出處與資料日期）、distribution_rate_disclaimer（配息率不代表報酬率）、
  bank_name（示範銀行）、complaint_patterns: {"service", "ombudsman": [regex]}、revolving_rate_pattern、
  fx_patterns、fx_warning_patterns、edu_patterns、pii_patterns、risk_disclosure_scope（"page"｜"document"）、
  rule_severity、rule_basis。
"""
from __future__ import annotations

import re
from typing import Any

from ..credit.masking import mask_ids, mask_obj
from .catalog import make_result, sort_results
from .products import check_product_facts, find_mentions
from .text import NText, find_quote, first_line, last_line, loose, negated, normalize

__all__ = ["run_ad_rules", "run_all_rules", "required_warnings_check", "normalize", "find_quote"]

FUND_TYPES = ("fund",)

# ---- 樣式的預設值（工程預設；policy 有就用 policy 的）----
RISK_PATTERNS = [r"投資一定有風險", r"有賺有賠", r"不保證", r"可能.{0,6}(?:損失|虧損|減損|下跌)", r"風險.{0,4}(?:自負|承擔)",
                 r"本金.{0,6}損失", r"謹慎理財", r"詳閱公開說明書"]
PERF_REQ = {
    "period": [r"\d{4}[/.\-年]\d{1,2}[/.\-月]\d{1,2}", r"資料期間", r"統計期間", r"截至", r"統計至"],
    "source": [r"資料來源", r"來源[:：]"],
    "basis": [r"計算基準", r"含息", r"(?:原幣|台幣|新臺幣|新台幣|美元)計算", r"以.{1,12}計算"],
}
SOURCE_PATTERNS = [r"資料來源", r"來源[:：]", r"根據.{1,20}(?:評比|統計|調查|排名)"]
DATE_PATTERNS = [r"\d{4}[/.\-年]\d{1,2}", r"截至", r"統計至", r"民國\d{2,3}年"]
COMPLAINT = {"service": [r"客服", r"服務專線", r"客戶服務", r"0800"], "ombudsman": [r"金融消費評議中心", r"評議中心"]}
REVOLVING_RATE = r"循環(?:信用)?(?:利息|年利率|利率)[^。;]{0,16}?\d+(?:\.\d+)?%?(?:~|至|-|–|到)\d+(?:\.\d+)?%"
FX_PATTERNS = [r"外幣", r"美元", r"美金", r"日圓", r"日幣", r"歐元", r"澳幣", r"人民幣", r"英鎊", r"usd", r"外匯"]
FX_WARNING = [r"匯率.{0,6}風險", r"匯兌.{0,6}(?:風險|損失)"]
EDU_PATTERNS = [r"講座", r"說明會", r"理財教育", r"金融教育", r"投資課程", r"理財課程", r"研習", r"理財教室"]
PII_PATTERNS = {
    "身分證字號": r"(?<![a-z0-9])[a-z][12]\d{8}(?!\d)",
    "示範身分證字號": r"fake-(?:id|tax)-[a-z0-9]{3,}",
    "手機號碼": r"(?<!\d)09\d{2}-?\d{3}-?\d{3}(?!\d)",
    "帳號": r"(?<![\d-])\d{3,4}-\d{2,4}-\d{6,8}(?![\d-])|(?<![\d-])\d{12,16}(?![\d-])",
}
RATE_RE = re.compile(r"(?:報酬率?|配息率|殖利率|年利率|利率|收益率|績效)[^。;!?\d%]{0,8}?[+\-]?\d+(?:\.\d+)?%")
PERF_RE = re.compile(r"(?:(?:過去|近|成立以來|累積|歷史|今年以來)[^。;!?]{0,10}?)?(?:績效|報酬率?|漲幅)"
                     r"[^。;!?\d%]{0,6}?[+\-]?\d+(?:\.\d+)?%")
DIST_RATE_RE = re.compile(r"(?:年化)?配息率[^。;!?\d%]{0,6}?\d+(?:\.\d+)?%")
RATE_ONLY_RE = re.compile(r"利率[^。;!?\d%]{0,8}?\d+(?:\.\d+)?%")
FIRST_EXCLUDE_NEXT = set("次條項頁期年天個階週月款類組")

# required_warnings 群組 → (規則, 適用條件)
GROUP_RULES = {"fund": "R-CP03", "fund_capital_distribution": "R-CP04", "fund_high_yield": "R-CP04",
               "credit_card": "R-CP12", "fx": "R-CP13"}
GROUP_ALIASES = {"基金": "fund", "配息來源": "fund_capital_distribution", "capital_distribution": "fund_capital_distribution",
                 "基金_配息來源": "fund_capital_distribution", "非投資等級債": "fund_high_yield",
                 "high_yield": "fund_high_yield", "基金_非投資等級債": "fund_high_yield", "信用卡": "credit_card",
                 "外幣": "fx", "存款": "deposit", "保險": "insurance"}


# ---------------------------------------------------------------- 共用
class Doc:
    """一份文件的正規化版本與共用判斷（每條規則都用同一份，只算一次）。"""

    def __init__(self, pages: list[str], doc_type: str, products: list[dict], policy: dict, banned: list[str],
                 shelf: list[dict] | None):
        self.pages = [p or "" for p in pages or []]
        self.doc_type = doc_type or "other"
        self.products = products
        self.policy = policy or {}
        self.banned = banned
        self.shelf = shelf
        self.nts = [NText(p) for p in self.pages]
        self.loose_all = loose("\n".join(self.pages))
        self.loose_pages = [loose(p) for p in self.pages]

    def hits(self, pattern: str | re.Pattern, pages: list[int] | None = None):
        """(頁碼, match, NText)；pattern 在正規化文字上比對。"""
        rx = re.compile(pattern) if isinstance(pattern, str) else pattern
        for i, nt in enumerate(self.nts):
            if pages is not None and i + 1 not in pages:
                continue
            for m in rx.finditer(nt.text):
                yield i + 1, m, nt

    def any_re(self, patterns: list[str], text: str) -> bool:
        return any(re.search(p, text) for p in patterns)

    def result(self, rule_id: str, *, page: int, nt: NText | None = None, start: int = 0, end: int = 0,
               message: str, key: str = "", scope: str = "span", evidence: dict | None = None,
               quote: str | None = None, offset: int | None = None) -> dict:
        if nt is not None and quote is None:
            quote = nt.orig(start, end)
            offset = nt.span(start, end)[0]
        return make_result(rule_id, self.policy, message=message, page=page, quote=quote or "",
                           offset=-1 if offset is None else offset, key=key, scope=scope, evidence=evidence)

    def anchor_end(self) -> tuple[int, str, int]:
        return last_line(self.pages)


def _p(policy: dict, key: str, default: Any) -> Any:
    v = policy.get(key)
    return default if v in (None, "", [], {}) else v


def _phrase_group(policy: dict, *names: str) -> list[str]:
    extra = policy.get("ad_extra_phrases") or {}
    if isinstance(extra, list):          # 只給一個清單：當作「禁用」
        return list(extra) if "banned" in names else []
    out: list[str] = []
    for n in names:
        out += [str(x) for x in extra.get(n) or []]
    return out


def banned_list(policy: dict, banned_phrases: list[str] | None) -> list[str]:
    """R-CP01 的用語：主清單（policy.json banned_phrases）＋ad_extra_phrases 的「禁用」組，去重保序。"""
    seen: dict[str, None] = {}
    for p in list(banned_phrases or []) + _phrase_group(policy, "banned", "禁用"):
        if p and normalize(p):
            seen.setdefault(p, None)
    return list(seen)


def need_source_list(policy: dict) -> list[str]:
    return _phrase_group(policy, "need_source", "需附出處")


def _phrase_hits(doc: Doc, phrases: list[str]) -> list[tuple[int, int, int, str, NText]]:
    """(頁碼, 正規化 start, end, 原詞, NText)；否定語境不算；被更長的詞包住的不報。"""
    found = []
    for pno, nt in enumerate(doc.nts, start=1):
        for phrase in phrases:
            q = normalize(phrase)
            if not q:
                continue
            start = 0
            while (pos := nt.text.find(q, start)) >= 0:
                start = pos + 1
                if negated(nt.text, pos):
                    continue
                found.append((pno, pos, pos + len(q), phrase, nt))
    found.sort(key=lambda f: (f[0], f[1], -(f[2] - f[1])))
    kept = []
    for f in found:
        if any(g[0] == f[0] and g[1] <= f[1] and f[2] <= g[2] and (g[1], g[2]) != (f[1], f[2]) for g in found):
            continue
        if any(g[0] == f[0] and (g[1], g[2]) == (f[1], f[2]) for g in kept):
            continue
        kept.append(f)
    return kept


# ---------------------------------------------------------------- 必要警語
def _warning_entries(policy: dict) -> list[dict]:
    """policy["required_warnings"] → [{"group", "text", "alternatives", "rule_id", "id"}]。"""
    raw = policy.get("required_warnings") or {}
    items: list[tuple[str, Any]] = []
    if isinstance(raw, dict):
        for g, vals in raw.items():
            for v in vals if isinstance(vals, list) else [vals]:
                items.append((g, v))
    elif isinstance(raw, list):
        for v in raw:
            if isinstance(v, dict):
                items.append((str(v.get("group") or v.get("doc_type") or ""), v))
    out = []
    for g, v in items:
        group = GROUP_ALIASES.get(g, g)
        if isinstance(v, str):
            v = {"text": v}
        if not isinstance(v, dict) or not v.get("text"):
            continue
        out.append({"group": group, "text": str(v["text"]), "alternatives": [str(a) for a in v.get("alternatives") or []],
                    "rule_id": v.get("rule_id") or GROUP_RULES.get(group), "id": v.get("id") or ""})
    return out


def _has_capital_distribution(doc: Doc) -> bool:
    return any((p.get("distribution") or {}).get("may_pay_from_capital") for p in doc.products)


def _has_high_yield(doc: Doc) -> bool:
    if any(re.search(r"非投資等級|高收益", str(p.get("name") or "")) for p in doc.products):
        return True
    return any(not negated(nt.text, m.start()) for _, m, nt in doc.hits(r"(?:非投資等級|高收益)債"))


def _is_fx(doc: Doc) -> bool:
    if doc.doc_type == "fx":
        return True
    pats = _p(doc.policy, "fx_patterns", FX_PATTERNS)
    return any(not negated(nt.text, m.start()) for p in pats for _, m, nt in doc.hits(p))


def _group_applies(doc: Doc, group: str) -> bool:
    if group == "fund":
        return doc.doc_type in FUND_TYPES
    if group == "fund_capital_distribution":
        return doc.doc_type in FUND_TYPES and _has_capital_distribution(doc)
    if group == "fund_high_yield":
        return doc.doc_type in FUND_TYPES and _has_high_yield(doc)
    if group == "credit_card":
        return doc.doc_type == "credit_card"
    if group == "fx":
        return _is_fx(doc)
    return group == doc.doc_type


def _warning_present(doc: Doc, entry: dict) -> bool:
    return any(loose(t) and loose(t) in doc.loose_all for t in [entry["text"], *entry["alternatives"]])


def _warnings(doc: Doc) -> list[dict]:
    out = []
    for e in _warning_entries(doc.policy):
        if _group_applies(doc, e["group"]):
            out.append({"text": e["text"], "ok": _warning_present(doc, e), "rule_id": e["rule_id"], "group": e["group"],
                        "id": e["id"]})
    return out


def required_warnings_check(pages: list[str], doc_type: str, products: list[dict] | list[str], policy: dict,
                            shelf: list[dict] | None = None) -> list[dict]:
    """依文件類型（與商品：配息來源、非投資等級債、外幣）應有的警語：[{"text", "ok", "rule_id", "group", "id"}]。"""
    doc = Doc(pages, doc_type, _resolve(products, shelf), policy, [], shelf)
    return _warnings(doc)


def _missing_result(doc: Doc, rule_id: str, missing: list[dict], anchor: tuple[int, str, int], what: str) -> dict:
    page, quote, offset = anchor
    texts = [w["text"] for w in missing]
    return doc.result(rule_id, page=page, quote=quote, offset=offset, scope="document", key=f"{rule_id}:missing",
                      message=f"缺{what}：" + "；".join(f"「{t}」" for t in texts),
                      evidence={"missing": texts, "anchor": "product_name" if rule_id == "R-CP04" else "last_line"})


# ---------------------------------------------------------------- 規則（每條一個函式，回 list[RuleResult]）
def rule_cp01(doc: Doc) -> list[dict]:
    out = []
    for pno, s, e, phrase, nt in _phrase_hits(doc, banned_list(doc.policy, doc.banned)):
        out.append(doc.result("R-CP01", page=pno, nt=nt, start=s, end=e, key=f"phrase:{phrase}",
                              message=f"使用保本或保證獲利類用語「{phrase}」，會讓人誤信保本或必定獲利",
                              evidence={"phrase": phrase}))
    return out


def rule_cp02(doc: Doc) -> list[dict]:
    banned = {normalize(p) for p in banned_list(doc.policy, doc.banned)}
    phrases = [p for p in need_source_list(doc.policy) if normalize(p) not in banned]
    src = _p(doc.policy, "source_patterns", SOURCE_PATTERNS)
    dates = _p(doc.policy, "date_patterns", DATE_PATTERNS)
    out = []
    for pno, s, e, phrase, nt in _phrase_hits(doc, phrases):
        if normalize(phrase) == "第一" and nt.text[e:e + 1] in FIRST_EXCLUDE_NEXT:
            continue
        has_src, has_date = doc.any_re(src, nt.text), doc.any_re(dates, nt.text)
        if has_src and has_date:
            continue
        lack = "、".join(x for x, ok in (("出處", has_src), ("資料日期", has_date)) if not ok)
        out.append(doc.result("R-CP02", page=pno, nt=nt, start=s, end=e, key=f"phrase:{phrase}",
                              message=f"「{phrase}」屬最高級或誇大用語，同頁沒有{lack}",
                              evidence={"phrase": phrase, "has_source": has_src, "has_date": has_date}))
    return out


def rule_cp03(doc: Doc) -> list[dict]:
    missing = [w for w in _warnings(doc) if w["rule_id"] == "R-CP03" and not w["ok"]]
    return [_missing_result(doc, "R-CP03", missing, doc.anchor_end(), "基金必要警語")] if missing else []


def rule_cp04(doc: Doc) -> list[dict]:
    missing = [w for w in _warnings(doc) if w["rule_id"] == "R-CP04" and not w["ok"]]
    if not missing:
        return []
    anchor = None
    names = {p.get("product_id") for p in doc.products
             if (p.get("distribution") or {}).get("may_pay_from_capital")
             or re.search(r"非投資等級|高收益", str(p.get("name") or ""))}
    if names and doc.shelf is not None:
        for m in find_mentions(doc.pages, doc.shelf):
            if m["product_id"] in names:
                anchor = (m["page"], m["quote"], m["offset"])
                break
    return [_missing_result(doc, "R-CP04", missing, anchor or first_line(doc.pages), "名稱後方的配息來源或非投資等級債警語")]


def rule_cp05(doc: Doc) -> list[dict]:
    if doc.doc_type in ("credit_card", "deposit"):
        return []
    req = {**PERF_REQ, **(doc.policy.get("perf_requirements") or {})}
    full = "".join(nt.text for nt in doc.nts)
    lack = [label for k, label in (("period", "期間"), ("source", "資料來源"), ("basis", "計算基準"))
            if not doc.any_re(list(req.get(k) or []), full)]
    if not lack:
        return []
    out = []
    for pno, m, nt in doc.hits(PERF_RE):
        out.append(doc.result("R-CP05", page=pno, nt=nt, start=m.start(), end=m.end(), key=f"perf:{m.group()}",
                              message=f"歷史績效數字沒有{'、'.join(lack)}", evidence={"missing": lack}))
    return out


def rule_cp06(doc: Doc) -> list[dict]:
    pats = _p(doc.policy, "risk_sentence_patterns", RISK_PATTERNS)
    whole = _p(doc.policy, "risk_disclosure_scope", "page") == "document"
    full = "".join(nt.text for nt in doc.nts)
    out = []
    flagged: set[int] = set()
    for pno, m, nt in doc.hits(RATE_RE):
        if pno in flagged:
            continue
        if doc.any_re(pats, full if whole else nt.text):
            continue
        flagged.add(pno)       # 一頁報一次（標第一個數字）
        out.append(doc.result("R-CP06", page=pno, nt=nt, start=m.start(), end=m.end(), key=f"page:{pno}",
                              message="出現報酬率、配息率或利率，" + ("文件" if whole else "同一頁") + "沒有風險揭露句",
                              evidence={"scope": "document" if whole else "page"}))
    return out


def rule_cp07(doc: Doc) -> list[dict]:
    if doc.doc_type not in ("deposit", "fund", "fx"):
        return []
    out = []
    for pno, m, nt in doc.hits(RATE_ONLY_RE):
        before = nt.text[max(0, m.start() - 2):m.start()]
        if "年" in before or "年" in m.group():
            continue
        out.append(doc.result("R-CP07", page=pno, nt=nt, start=m.start(), end=m.end(), key=f"rate:{m.group()}",
                              message="利率沒有寫成年利率", evidence={"kind": "annual_rate"}))
    disclaimer = str(_p(doc.policy, "distribution_rate_disclaimer", "配息率不代表報酬率"))
    if loose(disclaimer) not in doc.loose_all:
        for pno, m, nt in doc.hits(DIST_RATE_RE):
            out.append(doc.result("R-CP07", page=pno, nt=nt, start=m.start(), end=m.end(), key=f"dist:{m.group()}",
                                  message=f"配息率旁沒有「{disclaimer}」", evidence={"kind": "distribution_rate",
                                                                                   "required": disclaimer}))
            break
    return out


def rule_cp11(doc: Doc) -> list[dict]:
    full = "".join(nt.text for nt in doc.nts)
    bank = str(_p(doc.policy, "bank_name", "示範銀行"))
    comp = {**COMPLAINT, **(doc.policy.get("complaint_patterns") or {})}
    lack = []
    if normalize(bank) not in full:
        lack.append(f"本行名義（{bank}）")
    if not doc.any_re(list(comp.get("service") or []), full):
        lack.append("本行客服申訴管道")
    if not doc.any_re(list(comp.get("ombudsman") or []), full):
        lack.append("金融消費評議中心")
    if not lack:
        return []
    page, quote, offset = doc.anchor_end()
    return [doc.result("R-CP11", page=page, quote=quote, offset=offset, scope="document", key="R-CP11:missing",
                       message="缺" + "、".join(lack), evidence={"missing": lack})]


def rule_cp12(doc: Doc) -> list[dict]:
    if doc.doc_type != "credit_card":
        return []
    missing = [w for w in _warnings(doc) if w["rule_id"] == "R-CP12" and not w["ok"]]
    texts = [w["text"] for w in missing]
    rate_ok = any(True for _ in doc.hits(str(_p(doc.policy, "revolving_rate_pattern", REVOLVING_RATE))))
    if not rate_ok:
        texts.append("循環信用年利率區間")
    if not texts:
        return []
    page, quote, offset = doc.anchor_end()
    return [doc.result("R-CP12", page=page, quote=quote, offset=offset, scope="document", key="R-CP12:missing",
                       message="信用卡廣告缺：" + "；".join(f"「{t}」" for t in texts),
                       evidence={"missing": texts, "revolving_rate_present": rate_ok})]


def rule_cp13(doc: Doc) -> list[dict]:
    if not _is_fx(doc):
        return []
    entries = [w for w in _warnings(doc) if w["rule_id"] == "R-CP13"]
    if entries:
        if all(w["ok"] for w in entries):
            return []
        texts = [w["text"] for w in entries if not w["ok"]]
    else:
        full = "".join(nt.text for nt in doc.nts)
        if doc.any_re(_p(doc.policy, "fx_warning_patterns", FX_WARNING), full):
            return []
        texts = ["匯率風險說明"]
    page, quote, offset = doc.anchor_end()
    return [doc.result("R-CP13", page=page, quote=quote, offset=offset, scope="document", key="R-CP13:missing",
                       message="外幣或外幣計價商品缺匯率風險說明", evidence={"missing": texts})]


def rule_cp14(doc: Doc) -> list[dict]:
    full = "".join(nt.text for nt in doc.nts)
    if not doc.any_re(_p(doc.policy, "edu_patterns", EDU_PATTERNS), full):
        return []
    mentions = find_mentions(doc.pages, doc.shelf or doc.products)
    out, seen = [], set()
    for m in mentions:
        k = normalize(m["name"])
        if k in seen:
            continue
        seen.add(k)
        out.append(doc.result("R-CP14", page=m["page"], quote=m["quote"], offset=m["offset"], key=f"edu:{k}",
                              message=f"金融教育或講座類文件提到個別商品「{m['name']}」",
                              evidence={"name": m["name"], "product_id": m["product_id"]}))
    return out


def _mask_value(s: str) -> str:
    if "FAKE-" in s.upper():
        return mask_ids(s)
    chars = [c for c in s if c.isalnum()]
    keep = 2
    out, seen = [], 0
    total = len(chars)
    for c in s:
        if c.isalnum():
            seen += 1
            out.append(c if seen > total - keep else "*")
        else:
            out.append(c)
    return "".join(out)


def rule_cp15(doc: Doc) -> list[dict]:
    pats = {**PII_PATTERNS, **(doc.policy.get("pii_patterns") or {})}
    out = []
    for label, pat in pats.items():
        for pno, m, nt in doc.hits(pat):
            raw = nt.orig(m.start(), m.end())
            masked = _mask_value(raw)
            s, _ = nt.span(m.start(), m.end())
            out.append(doc.result("R-CP15", page=pno, quote=masked, offset=s, key=f"pii:{label}:{masked}",
                                  message=f"出現疑似真實個資（{label}：{masked}），對外文件請刪除或改用示意",
                                  evidence={"kind": label, "masked": masked, "length": len(raw)}))
    return out


AD_RULES = {"R-CP01": rule_cp01, "R-CP02": rule_cp02, "R-CP03": rule_cp03, "R-CP04": rule_cp04, "R-CP05": rule_cp05,
            "R-CP06": rule_cp06, "R-CP07": rule_cp07, "R-CP11": rule_cp11, "R-CP12": rule_cp12, "R-CP13": rule_cp13,
            "R-CP14": rule_cp14, "R-CP15": rule_cp15}


# ---------------------------------------------------------------- 總入口
def _resolve(products: list[dict] | list[str] | None, shelf: list[dict] | None) -> list[dict]:
    by_id = {p.get("product_id"): p for p in shelf or []}
    out = []
    for p in products or []:
        if isinstance(p, dict):
            out.append(p)
        elif p in by_id:
            out.append(by_id[p])
    return out


def run_ad_rules(pages: list[str], doc_type: str, products: list[dict] | list[str], policy: dict,
                 banned_phrases: list[str], *, shelf: list[dict] | None = None,
                 include_product_facts: bool = False) -> list[dict]:
    """R-CP01～R-CP07、R-CP11～R-CP15（只回有問題的）。products：貨架商品 dict 或商品 ID（給 ID 時要給 shelf）。
    include_product_facts=True 時連 R-CP08、R-CP09 一起跑（要給 shelf）。同一份輸入結果固定；個資已遮罩。"""
    prods = _resolve(products, shelf)
    doc = Doc(pages, doc_type, prods, policy or {}, list(banned_phrases or []), shelf)
    results: list[dict] = []
    for rule_id, fn in AD_RULES.items():
        try:
            results += fn(doc)
        except Exception as e:  # 規則本身出錯：當作 BLOCK，畫面看得到原因
            results.append(make_result(rule_id, policy, message=f"檢查時發生錯誤：{e}", page=1, quote="",
                                       key=f"{rule_id}:error", scope="document", evidence={"error": type(e).__name__},
                                       severity="BLOCK"))
    if include_product_facts and shelf is not None:
        ids = [p.get("product_id") for p in prods if p.get("product_id")]
        results += check_product_facts(doc.pages, ids, None, shelf, policy)
    return mask_obj(sort_results(results))


def run_all_rules(pages: list[str], doc_type: str, product_ids: list[str], policy: dict, banned_phrases: list[str],
                  shelf: list[dict]) -> list[dict]:
    """複檢與修訂稿重檢用：R-CP01～R-CP15 全部（含 R-CP08、R-CP09；商品提及依新文字重算）。"""
    return run_ad_rules(pages, doc_type, list(product_ids or []), policy, banned_phrases, shelf=shelf,
                        include_product_facts=True)
