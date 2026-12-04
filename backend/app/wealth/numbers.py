"""數字追溯（R-W14、鐵律 8）：文字裡的每個數字都要能在工具結果（facts）裡找到。

- extract_numbers：抽數字並正規化（千分位、小數、%、萬、億、千、元、年、個月、歲、天、NT$ 前綴）
- 排除不算「數字」的：日期（2026-11-30、2026 年 3 月、12/20、12 月 20 日）、時間、條號與序數（第 10 條）、
  商品代號（WP-007）、引用 ID（KB-POL-02-03）、規則 ID（R-W05）、RR 等級（RR4、PRR 4）、
  西元年（2035 基金）、條列編號（行首「1.」「(1)」）
- collect_facts：遞迴收集 dict／list 裡的數字；|x| ≤ 10 的小數另外記 ×100（0.045 也記 4.5）
- untraced_numbers：容許四捨五入到文字顯示的位數（「約 800 萬」對 7,996,512 通過；「4.5%」對 0.04512 通過）；
  不分正負（「跌 25.3%」對 −0.253 通過）；0 一律通過；年↔月可互換（「10 年」對 120 個月通過）
"""
from __future__ import annotations

import math
import re
from collections.abc import Iterable
from typing import Any

# 全形數字與符號 → 半形（一對一，位置不變）
_FULLWIDTH = str.maketrans("０１２３４５６７８９％．＄－＋", "0123456789%.$-+")

_EXCLUDE = [
    # 引用 ID、商品代號、規則 ID、客戶／持有編號、RR4……：英文開頭且含數字的代碼
    re.compile(r"(?<![A-Za-z0-9])(?=[A-Za-z0-9_-]*\d)[A-Za-z][A-Za-z0-9]*(?:[-_][A-Za-z0-9]+)*"),
    re.compile(r"(?<![A-Za-z])P?RR\s*[:：]?\s*\d+(?:\.\d+)?"),            # RR 4、PRR 4
    re.compile(r"\d{4}\s*[-/.]\s*\d{1,2}(?:\s*[-/.]\s*\d{1,2})?(?![\d])"),  # 2026-11-30、2026/11、2026-11
    re.compile(r"\d{2,4}\s*年\s*\d{1,2}\s*月(?:\s*\d{1,2}\s*[日號])?"),       # 2026 年 3 月（20 日）、115 年 3 月
    re.compile(r"\d{1,2}\s*月\s*\d{1,2}\s*[日號]"),                         # 12 月 20 日
    re.compile(r"(?<![\d/])\d{1,2}/\d{1,2}(?![\d/])"),                      # 12/20
    re.compile(r"(?<![\d.])\d{1,2}\s*月"),                                 # 3 月（月份名稱；「6 個月」不受影響）
    re.compile(r"民國\s*\d{2,3}\s*年"),
    re.compile(r"(?<![\d,.])(?:19|20)\d{2}\s*(?:年度|年底|年初|年中|全年|年)"),  # 2026 年、2022 全年
    re.compile(r"(?<![\d,.])(?:19|20)\d{2}(?![\d,.%])(?!\s*(?:萬|億|千|元|%|個月|歲|天|日|檔|筆|位|次|倍|個))"),  # 2035 基金
    re.compile(r"(?<!\d)\d{1,2}:\d{2}(?::\d{2})?"),                        # 10:30
    re.compile(r"第\s*\d+(?:\s*[-之]\s*\d+)?"),                            # 第 10 條、第 2 段、第 10-1 條
    re.compile(r"(?m)^[ \t]*(?:#+[ \t]*)?\d{1,2}[.、)）](?!\d)"),           # 行首條列「1.」「2、」
    re.compile(r"[（(]\s*\d{1,2}\s*[)）]"),                                 # （1）
    # 流程 A 的專有名詞：401 報表（營業稅申報書）、5P 授信原則
    re.compile(r"(?<![\d,.])401(?=\s*(?:銷項|進項|報表|申報|營業稅|表|$|[，。、；）)]))"),
    re.compile(r"(?<![\d,.])5P(?![A-Za-z])"),
]

_NUMBER = re.compile(r"""
    (?P<prefix>NT\$|NTD|新台幣|新臺幣)?\s*
    (?P<sign>[-−+])?
    (?<![\d.])(?<!\d,)
    (?P<num>\d{1,3}(?:,\d{3})+(?:\.\d+)?(?!\d)|\d+(?:\.\d+)?)
    (?P<unit>\s*(?:%|個百分點|百分點|千萬元|千萬|百萬元|百萬|萬元|萬|億元|億|千元|千|元|個月|年|歲|個營業日|營業日|天|日))?
""", re.X)

# unit → (kind, 換算倍數)
_UNITS = {
    "%": ("percent", 0.01), "個百分點": ("percent", 0.01), "百分點": ("percent", 0.01),
    "千萬元": ("amount", 1e7), "千萬": ("amount", 1e7), "百萬元": ("amount", 1e6), "百萬": ("amount", 1e6),
    "萬元": ("amount", 1e4), "萬": ("amount", 1e4), "億元": ("amount", 1e8), "億": ("amount", 1e8),
    "千元": ("amount", 1e3), "千": ("amount", 1e3), "元": ("amount", 1.0),
    "個月": ("months", 1.0), "年": ("years", 1.0), "歲": ("age", 1.0),
    "個營業日": ("days", 1.0), "營業日": ("days", 1.0), "天": ("days", 1.0), "日": ("days", 1.0),
}


def _mask(text: str) -> str:
    """把不算數字的片段換成等長空白（位置不變，raw 可以從原文取）。"""
    chars = list(text.translate(_FULLWIDTH))
    work = "".join(chars)
    for pattern in _EXCLUDE:
        for m in pattern.finditer(work):
            for k in range(m.start(), m.end()):
                chars[k] = " "
        work = "".join(chars)
    return work


def extract_numbers(text: str) -> list[dict]:
    """回 [{"raw", "value", "kind", "shown", "decimals", "scale"}]；value 已正規化（800 萬→8000000、4.5%→0.045）。"""
    if not text:
        return []
    masked = _mask(text)
    out = []
    for m in _NUMBER.finditer(masked):
        num = m.group("num")
        unit = (m.group("unit") or "").strip()
        shown = float(num.replace(",", ""))
        decimals = len(num.split(".", 1)[1]) if "." in num else 0
        if unit:
            kind, scale = _UNITS[unit]
        elif m.group("prefix"):
            kind, scale = "amount", 1.0
        else:
            kind, scale = "number", 1.0
        sign = -1.0 if m.group("sign") in ("-", "−") else 1.0
        start = m.start("prefix") if m.group("prefix") else (m.start("sign") if m.group("sign") else m.start("num"))
        end = m.end("unit") if m.group("unit") else m.end("num")
        out.append({"raw": text[start:end].strip(), "value": sign * shown * scale, "kind": kind,
                    "shown": shown, "decimals": decimals, "scale": scale})
    return out


def _walk(obj: Any) -> Iterable[float]:
    if isinstance(obj, bool) or obj is None:
        return
    if isinstance(obj, (int, float)):
        if not (isinstance(obj, float) and (math.isnan(obj) or math.isinf(obj))):
            yield obj
        return
    if isinstance(obj, dict):
        for v in obj.values():
            yield from _walk(v)
    elif isinstance(obj, (list, tuple, set)):
        for v in obj:
            yield from _walk(v)


def collect_facts(obj: Any) -> list[float]:
    """遞迴收集數字；|x| ≤ 10 的小數（比例、報酬）另記 ×100，讓「4.5」也對得到 0.045。"""
    seen: set[float] = set()
    out: list[float] = []
    for x in _walk(obj):
        cands = [float(x)]
        if isinstance(x, float) and abs(x) <= 10:
            cands.append(x * 100)
        for c in cands:
            key = round(c, 10)
            if key not in seen:
                seen.add(key)
                out.append(c)
    return out


def _scales(entry: dict) -> list[float]:
    """數字可以對到 facts 的哪些單位：fact ÷ scale ≈ 文字上顯示的數字。"""
    kind, scale = entry["kind"], entry["scale"]
    if kind == "percent":
        return [0.01, 1.0]          # 0.045 或 4.5 都算
    if kind == "years":
        return [1.0, 12.0]          # 10 年 ↔ 120 個月
    if kind == "months":
        return [1.0, 1 / 12]        # 6 個月 ↔ 0.5 年
    return [scale]


def is_traced(entry: dict, facts: Iterable[float]) -> bool:
    shown = abs(entry["shown"])
    if shown == 0:
        return True
    tol = 0.5 * 10 ** (-entry["decimals"]) + 1e-9
    for f in facts:
        af = abs(f)
        for s in _scales(entry):
            if abs(af / s - shown) <= tol:
                return True
    return False


def untraced_numbers(text: str, facts: Iterable[float]) -> list[str]:
    """回找不到出處的數字原文（不重複、照出現順序）。"""
    facts = list(facts)
    out: list[str] = []
    for entry in extract_numbers(text):
        if not is_traced(entry, facts) and entry["raw"] not in out:
            out.append(entry["raw"])
    return out
