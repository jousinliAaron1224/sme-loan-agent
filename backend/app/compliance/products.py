"""文件分類與商品核對（F-104、F-106；R-CP08、R-CP09）：純程式，不經模型（T-HN-077）。

- classify_document：關鍵字判斷文件類型（DOC_TYPES），再找文件提到的商品：
  1. 貨架商品全名（`data/wealth/products.json` 的 name；括號後綴可省略），長的先比；
  2. 商品代碼（WP-004）；
  3. 「示範○○基金／ETF」這種商品名但貨架上沒有（R-CP09 的來源；「示範銀行…」不算）。
  判斷不出類型時 doc_type＝"other"、by＝None（交給 AI 判斷，畫面標「AI 判斷」）。
- product_fact_table／check_product_facts：文件寫的計價幣別、風險等級（RRn）、配息頻率、保本、費用
  跟貨架比對；不一致 → R-CP08 BLOCK；宣傳的商品不在貨架 → R-CP09 BLOCK。
  一段敘述屬於哪檔商品：只有一檔就是它；多檔時取同一頁、位置在前面最近的那檔。
"""
from __future__ import annotations

import re
from typing import Any

from .catalog import make_result
from .text import NText, negated, normalize

# 文件類型關鍵字（工程預設；比對正規化後的文字，英文小寫）
DOC_KEYWORDS: dict[str, tuple[str, ...]] = {
    "fund": ("基金", "etf", "淨值", "配息", "經理費", "公開說明書", "申購", "債券"),
    "credit_card": ("信用卡", "刷卡", "卡友", "循環信用", "年費", "新戶", "簽帳", "回饋"),
    "deposit": ("定存", "存款", "活存", "定期存款", "優利"),
    "fx": ("外幣", "匯率", "換匯", "外匯"),
    "insurance": ("保險", "保單", "保費", "壽險", "投保", "理賠"),
    "brand": ("品牌", "形象", "公益", "永續"),
}
FUND_TYPES_SUFFIX = ("_fund", "etf", "money_market", "structured_note")

_CODE_RE = re.compile(r"(?<![a-z0-9])wp-?(\d{3})(?!\d)")
_GENERIC_RE = re.compile(r"示範[一-鿿a-z0-9&]{1,24}?(?:基金|etf)")
_PAREN_RE = re.compile(r"[（(][^）)]*[）)]$")

CURRENCY_WORDS = {"新臺幣": "TWD", "新台幣": "TWD", "臺幣": "TWD", "台幣": "TWD", "twd": "TWD", "美元": "USD",
                  "美金": "USD", "usd": "USD", "日圓": "JPY", "日幣": "JPY", "jpy": "JPY", "歐元": "EUR", "eur": "EUR",
                  "澳幣": "AUD", "aud": "AUD", "人民幣": "CNY", "cny": "CNY", "英鎊": "GBP", "gbp": "GBP"}
CURRENCY_LABEL = {"TWD": "台幣", "USD": "美元", "JPY": "日圓", "EUR": "歐元", "AUD": "澳幣", "CNY": "人民幣", "GBP": "英鎊"}
_CUR_ALT = "|".join(sorted(CURRENCY_WORDS, key=len, reverse=True))
_CURRENCY_RE = re.compile(rf"(?:計價幣別[:：]?({_CUR_ALT}))|(?:({_CUR_ALT})計價)")
_RR_RE = re.compile(r"(?<![a-z])rr([1-5])(?!\d)")
FREQ_PATTERNS = [
    (re.compile(r"月月(?:領息|配息|配)|每月配息|(?<!年)月配息?"), "monthly"),
    (re.compile(r"每季配息|季配息?"), "quarterly"),
    (re.compile(r"每半年配息|半年配息?"), "semiannual"),
    (re.compile(r"每年配息|(?<![化每半])年配(?!息率)息?"), "annual"),
    (re.compile(r"不配息"), "none"),
]
FREQ_LABEL = {"monthly": "月配息", "quarterly": "季配息", "semiannual": "半年配息", "annual": "年配息", "none": "不配息"}
_PROTECT_RE = re.compile(r"保本")
_FREE_FEE_RE = re.compile(r"(?:免|零|0)(?:申購)?手續費")
_MGMT_FEE_RE = re.compile(r"經理費率?[:：]?(?:每年)?(?:約)?(\d+(?:\.\d+)?)%")
_SUB_FEE_RE = re.compile(r"申購手續費率?[:：]?(?:最高)?(\d+(?:\.\d+)?)%")


# ---------------------------------------------------------------- 找商品
def _shelf_names(shelf: list[dict]) -> list[tuple[str, dict]]:
    names: list[tuple[str, dict]] = []
    for p in shelf or []:
        name = str(p.get("name") or "")
        if not name:
            continue
        variants = {normalize(name)}
        short = _PAREN_RE.sub("", name).strip()
        if short and short != name:
            variants.add(normalize(short))
        names += [(v, p) for v in variants if v]
    return sorted(names, key=lambda x: len(x[0]), reverse=True)


def _overlaps(s: int, e: int, taken: list[tuple[int, int]]) -> bool:
    return any(s < e2 and s2 < e for s2, e2 in taken)


def find_mentions(pages: list[str], shelf: list[dict]) -> list[dict]:
    """文件提到的商品：[{name, product_id, on_shelf, kind: name|code|generic, page, quote, offset}]（依頁、位置排序）。"""
    by_id = {str(p.get("product_id")).upper(): p for p in shelf or []}
    names = _shelf_names(shelf)
    out: list[dict] = []
    for pno, page in enumerate(pages, start=1):
        nt = NText(page or "")
        text = nt.text
        taken: list[tuple[int, int]] = []

        def add(s: int, e: int, kind: str, product: dict | None, name: str) -> None:
            taken.append((s, e))
            os_, _ = nt.span(s, e)
            out.append({"name": name, "product_id": (product or {}).get("product_id"), "on_shelf": product is not None,
                        "kind": kind, "page": pno, "quote": nt.orig(s, e), "offset": os_, "_n": s})

        for norm_name, product in names:
            start = 0
            while (pos := text.find(norm_name, start)) >= 0:
                if not _overlaps(pos, pos + len(norm_name), taken):
                    add(pos, pos + len(norm_name), "name", product, str(product.get("name")))
                start = pos + 1
        for m in _CODE_RE.finditer(text):
            if _overlaps(m.start(), m.end(), taken):
                continue
            pid = f"WP-{m.group(1)}"
            product = by_id.get(pid)
            add(m.start(), m.end(), "code", product, str(product.get("name")) if product else pid)
        for pos in [m.start() for m in re.finditer("示範", text)]:
            if text.startswith("示範銀行", pos) or _overlaps(pos, pos + 2, taken):
                continue
            m = _GENERIC_RE.match(text, pos)
            if m and not _overlaps(m.start(), m.end(), taken):
                add(m.start(), m.end(), "generic", None, nt.orig(m.start(), m.end()))
    out.sort(key=lambda x: (x["page"], x["offset"]))
    for m in out:
        m.pop("_n", None)
    return out


def _is_fund(product: dict) -> bool:
    t = str(product.get("type") or "")
    return t.endswith(FUND_TYPES_SUFFIX)


def classify_document(pages: list[str], shelf: list[dict], keywords: dict[str, tuple[str, ...]] | None = None) -> dict:
    """回 {"doc_type", "product_ids", "mentions", "by": "rule"|None, "scores"}；by=None 表示程式判斷不出來（交給 AI）。"""
    text = normalize("\n".join(pages or []))
    scores = {k: sum(text.count(w) for w in words) for k, words in (keywords or DOC_KEYWORDS).items()}
    mentions = find_mentions(pages, shelf)
    product_ids: list[str] = []
    for m in mentions:
        if m["on_shelf"] and m["product_id"] not in product_ids:
            product_ids.append(m["product_id"])
    by_id = {p.get("product_id"): p for p in shelf or []}
    for pid in product_ids:
        p = by_id.get(pid) or {}
        if _is_fund(p):
            scores["fund"] = scores.get("fund", 0) + 3
        elif str(p.get("type") or "").startswith("deposit"):
            scores["deposit"] = scores.get("deposit", 0) + 3
    if any(not m["on_shelf"] and m["kind"] == "generic" for m in mentions):
        scores["fund"] = scores.get("fund", 0) + 3
    best = max(scores, key=lambda k: scores[k]) if scores else "other"
    if not scores or scores[best] == 0:
        return {"doc_type": "other", "product_ids": product_ids, "mentions": mentions, "by": None, "scores": scores}
    return {"doc_type": best, "product_ids": product_ids, "mentions": mentions, "by": "rule", "scores": scores}


# ---------------------------------------------------------------- 商品事實核對
def _owner(pno: int, offset: int, product_ids: list[str], mentions: list[dict]) -> str | None:
    if not product_ids:
        return None
    if len(product_ids) == 1:
        return product_ids[0]
    before = [m for m in mentions if m["on_shelf"] and m["product_id"] in product_ids and m["page"] == pno
              and m["offset"] <= offset]
    return before[-1]["product_id"] if before else product_ids[0]


def _fmt_pct(v: Any) -> str:
    return f"{float(v):g}%"


def product_fact_table(pages: list[str], product_ids: list[str], mentions: list[dict] | None,
                       shelf: list[dict]) -> list[dict]:
    """文件寫的 vs 貨架資料（畫面「商品核對」分頁、意見書第四段）：
    [{product_id, name, field, label, doc_value, shelf_value, ok, page, quote, offset}]。
    field：currency／risk_level／distribution／principal_protected／subscription_fee／management_fee／on_shelf。"""
    if mentions is None:
        mentions = find_mentions(pages, shelf)
    by_id = {p.get("product_id"): p for p in shelf or []}
    product_ids = [pid for pid in (product_ids or []) if pid in by_id]
    rows: list[dict] = []

    def row(pid: str | None, name: str, field: str, label: str, doc_value: str, shelf_value: str, ok: bool,
            pno: int, quote: str, offset: int) -> None:
        rows.append({"product_id": pid, "name": name, "field": field, "label": label, "doc_value": doc_value,
                     "shelf_value": shelf_value, "ok": ok, "page": pno, "quote": quote, "offset": offset})

    seen_off: set[str] = set()
    for m in mentions:
        if m["on_shelf"]:
            continue
        k = normalize(m["name"])
        if k in seen_off:
            continue
        seen_off.add(k)
        row(None, m["name"], "on_shelf", "是否在貨架", m["quote"], "貨架上沒有這檔商品", False, m["page"], m["quote"],
            m["offset"])

    if not product_ids:
        return rows
    for pno, page in enumerate(pages, start=1):
        nt = NText(page or "")
        text = nt.text

        def emit(s: int, e: int, field: str, label: str, doc_value: str, shelf_fn) -> None:
            os_, _ = nt.span(s, e)
            pid = _owner(pno, os_, product_ids, mentions)
            if pid is None:
                return
            p = by_id[pid]
            shelf_value, ok = shelf_fn(p)
            if shelf_value is None:
                return
            row(pid, str(p.get("name")), field, label, doc_value, shelf_value, ok, pno, nt.orig(s, e), os_)

        for m in _CURRENCY_RE.finditer(text):
            code = CURRENCY_WORDS[m.group(1) or m.group(2)]
            emit(m.start(), m.end(), "currency", "計價幣別", CURRENCY_LABEL.get(code, code),
                 lambda p, c=code: (CURRENCY_LABEL.get(p.get("currency"), p.get("currency")),
                                    p.get("currency") == c) if p.get("currency") else (None, True))
        for m in _RR_RE.finditer(text):
            lvl = int(m.group(1))
            emit(m.start(), m.end(), "risk_level", "風險等級", f"RR{lvl}",
                 lambda p, v=lvl: (f"RR{p['rr']}", int(p["rr"]) == v) if p.get("rr") else (None, True))
        for rx, freq in FREQ_PATTERNS:
            for m in rx.finditer(text):
                emit(m.start(), m.end(), "distribution", "配息頻率", FREQ_LABEL[freq],
                     lambda p, f=freq: (FREQ_LABEL.get((p.get("distribution") or {}).get("frequency") or "none",
                                                       "不配息"),
                                        ((p.get("distribution") or {}).get("frequency") or "none") == f))
        for m in _PROTECT_RE.finditer(text):
            if negated(text, m.start()):
                continue
            emit(m.start(), m.end(), "principal_protected", "保本", "保本",
                 lambda p: ("保本" if p.get("principal_protected") else "非保本", bool(p.get("principal_protected"))))
        for m in _FREE_FEE_RE.finditer(text):
            emit(m.start(), m.end(), "subscription_fee", "申購手續費", "0%",
                 lambda p: (_fmt_pct((p.get("fees") or {}).get("subscription_pct") or 0),
                            float((p.get("fees") or {}).get("subscription_pct") or 0) == 0))
        for m in _SUB_FEE_RE.finditer(text):
            v = float(m.group(1))
            emit(m.start(), m.end(), "subscription_fee", "申購手續費", _fmt_pct(v),
                 lambda p, v=v: (_fmt_pct((p.get("fees") or {}).get("subscription_pct") or 0),
                                 abs(float((p.get("fees") or {}).get("subscription_pct") or 0) - v) < 1e-6))
        for m in _MGMT_FEE_RE.finditer(text):
            v = float(m.group(1))
            emit(m.start(), m.end(), "management_fee", "經理費", _fmt_pct(v),
                 lambda p, v=v: (_fmt_pct((p.get("fees") or {}).get("management_pct") or 0),
                                 abs(float((p.get("fees") or {}).get("management_pct") or 0) - v) < 1e-6))
    rows.sort(key=lambda r: (r["page"], r["offset"]))
    return rows


def check_product_facts(pages: list[str], product_ids: list[str], mentions: list[dict] | None, shelf: list[dict],
                        policy: dict | None = None) -> list[dict]:
    """R-CP08（商品事實不一致）、R-CP09（商品不在貨架）→ list[RuleResult]；同一個問題（商品＋欄位＋文件寫法）只報一次。"""
    results: list[dict] = []
    seen: set[tuple] = set()
    rows = product_fact_table(pages, product_ids, mentions, shelf)
    for r in rows:
        if r["ok"]:
            continue
        if r["field"] == "on_shelf":
            results.append(make_result(
                "R-CP09", policy, page=r["page"], quote=r["quote"], offset=r["offset"], key=f"off:{normalize(r['name'])}",
                message=f"宣傳的「{r['name']}」不在本行貨架上（未核准或未上架）",
                evidence={"name": r["name"], "on_shelf": False}))
            continue
        k = (r["product_id"], r["field"], r["doc_value"])
        if k in seen:
            for res in results:
                if res["key"] == f"{r['product_id']}:{r['field']}" and res["evidence"].get("doc_value") == r["doc_value"]:
                    res["evidence"]["occurrences"] += 1
            continue
        seen.add(k)
        results.append(make_result(
            "R-CP08", policy, page=r["page"], quote=r["quote"], offset=r["offset"], key=f"{r['product_id']}:{r['field']}",
            message=f"文件寫「{r['doc_value']}」，貨架 {r['product_id']} 是「{r['shelf_value']}」（{r['label']}不一致）",
            evidence={"product_id": r["product_id"], "name": r["name"], "field": r["field"], "label": r["label"],
                      "doc_value": r["doc_value"], "shelf_value": r["shelf_value"], "occurrences": 1}))
    return results
