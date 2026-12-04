"""流程 C 的文字工具（README 15.5、10.3）：正規化＋回推原始文字位置、找原文片段、否定語境。

- normalize：NFKC（全形轉半形）＋英文轉小寫＋去掉所有空白與換行。規則都在正規化後的文字上比對，
  回傳時用 NText.idx 推回**原始**文字（前端拿原始片段去標色）。
- loose：再去掉標點（警語、風險揭露句這類「整句」比對用，標點寫法不同也算有）。
- 純標準函式庫；不 import LLM 閘道或模型 SDK（T-HN-077）。
"""
from __future__ import annotations

import unicodedata

# 否定語境（同 A 的 credit/compliance.py，長的放前面）：「不保證獲利」「並非無風險」不算違規
NEGATION_PREFIXES = ("不代表", "不構成", "不等於", "不得", "不能", "並非", "不是", "沒有", "尚未", "絕非",
                     "未", "非", "不", "無")


class NText:
    """一段原始文字的正規化版本；idx[i] = 正規化第 i 個字在原始文字的位置。"""

    __slots__ = ("raw", "text", "idx")

    def __init__(self, raw: str, loose: bool = False):
        self.raw = raw or ""
        chars: list[str] = []
        idx: list[int] = []
        for i, ch in enumerate(self.raw):
            for c in unicodedata.normalize("NFKC", ch).lower():
                if c.isspace() or (loose and not c.isalnum()):
                    continue
                chars.append(c)
                idx.append(i)
        self.text = "".join(chars)
        self.idx = idx

    def span(self, start: int, end: int) -> tuple[int, int]:
        """正規化的 [start, end) → 原始文字的 [s, e)。"""
        if not self.idx or end <= start:
            return 0, 0
        return self.idx[start], self.idx[end - 1] + 1

    def orig(self, start: int, end: int) -> str:
        s, e = self.span(start, end)
        return self.raw[s:e]


def normalize(text: str) -> str:
    return NText(text or "").text


def loose(text: str) -> str:
    return NText(text or "", loose=True).text


def negated(norm_text: str, index: int) -> bool:
    """正規化文字裡 index 位置的詞前面緊接否定詞。"""
    return any(norm_text[max(0, index - len(p)):index] == p for p in NEGATION_PREFIXES)


def locate(page: str, quote: str) -> tuple[int, int] | None:
    """在一頁原始文字裡找 quote（先比正規化，找不到再比去標點），回原始的 (start, end)。"""
    for is_loose in (False, True):
        q = NText(quote or "", loose=is_loose).text
        if not q:
            continue
        nt = NText(page or "", loose=is_loose)
        pos = nt.text.find(q)
        if pos >= 0:
            return nt.span(pos, pos + len(q))
    return None


def find_quote(pages: list[str], quote: str, prefer_page: int | None = None) -> tuple[int, str] | None:
    """在文件裡找原文片段：回 (頁碼, 原始片段)；找不到回 None。prefer_page（1 起算）先找。"""
    order = list(range(len(pages)))
    if prefer_page and 1 <= prefer_page <= len(pages):
        order.remove(prefer_page - 1)
        order.insert(0, prefer_page - 1)
    for i in order:
        sp = locate(pages[i], quote)
        if sp:
            return i + 1, pages[i][sp[0]:sp[1]]
    return None


def last_line(pages: list[str]) -> tuple[int, str, int]:
    """文件最後一行非空白文字：(頁碼, 原始文字, 該頁的位置)。缺警語這類「整份文件」的規則用它當標記位置，
    建議改法＝這一行＋補上的警語（套回後警語就接在文件最後）。"""
    for i in range(len(pages) - 1, -1, -1):
        page = pages[i] or ""
        end = len(page.rstrip())
        if end == 0:
            continue
        start = page.rfind("\n", 0, end) + 1
        line = page[start:end]
        lead = len(line) - len(line.lstrip())
        return i + 1, line.strip(), start + lead
    return 1, "", -1


def first_line(pages: list[str]) -> tuple[int, str, int]:
    """文件第一行非空白文字（通常是標題）：(頁碼, 原始文字, 該頁的位置)。"""
    for i, page in enumerate(pages):
        page = page or ""
        offset = 0
        for line in page.split("\n"):
            if line.strip():
                return i + 1, line.strip(), offset + (len(line) - len(line.lstrip()))
            offset += len(line) + 1
    return 1, "", -1
