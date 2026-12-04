"""F-40 出處（共用）。每個數字是一個 fact，連到憑證欄位；推導值連到它用到的 fact。
文字裡用 ⟦顯示文字|fact_id⟧ 標記，前端變成可點的數字。沒有出處的數字不會被標記，模型輸出若出現就不採用。"""
from __future__ import annotations

import re
from typing import Any

from .engine import store

MARK = re.compile(r"⟦([^|⟧]*)\|([^⟧]*)⟧")
_UNIT = re.compile(r"(?<![\w.,])(\d[\d,]*(?:\.\d+)?)\s*(個百分點|個月|萬元|萬|元|%|％|成|倍|天|次|件)")

# 區間只寫一次單位：「21.4～21.6 萬元」的第一個數字借用後面的單位
_LINK = re.compile(r"(?<![\w.,])(\d[\d,]*(?:\.\d+)?)(?:\s*(個百分點|個月|萬元|萬|元|%|％|成|倍|天|次|件)|(?=\s*[～~]\s*\d[\d,]*(?:\.\d+)?\s*(萬元|萬|%|％)))")


def manifest() -> dict[str, dict]:
    return {d["doc_id"]: d for d in store.load("demo/sources/manifest.json")["items"]}


def plain(text: str) -> str:
    """去掉標記，只留文字（給模型、稽核、比對用）。"""
    return MARK.sub(lambda m: m.group(1), text)


def plain_obj(o: Any) -> Any:
    if isinstance(o, str):
        return plain(o)
    if isinstance(o, dict):
        return {k: plain_obj(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [plain_obj(v) for v in o]
    return o


def used(o: Any) -> set[str]:
    if isinstance(o, str):
        return {m.group(2) for m in MARK.finditer(o)}
    if isinstance(o, dict):
        return set().union(*(used(v) for v in o.values())) if o else set()
    if isinstance(o, (list, tuple)):
        return set().union(*(used(v) for v in o)) if o else set()
    return set()


class Facts:
    def __init__(self) -> None:
        self.d: dict[str, dict] = {}

    def src(self, fid: str, value, text: str, doc_id: str, field: str) -> str:
        doc = manifest()[doc_id]
        page = doc["pages"][0]
        f = next(x for x in page["fields"] if x["field"] == field)
        self.d[fid] = {"value": value, "text": text, "label": f["label"], "formula": "", "inputs": [],
                       "evidence": [{"doc_id": doc_id, "doc_code": doc["doc_code"], "title": doc["title"], "page": page["page"], "image": page["image"],
                                     "ratio": page["height"] / page["width"], "field": field, "label": f["label"], "value": f["value"], "bbox": f["bbox"]}]}
        return fid

    def calc(self, fid: str, value, text: str, label: str, inputs: list[str], formula: str = "") -> str:
        """formula 可含標記。"""
        self.d[fid] = {"value": value, "text": text, "label": label, "formula": formula, "inputs": inputs, "evidence": []}
        return fid

    def said(self, fid: str, value, text: str, label: str) -> str:
        """使用者自己填的數字：出處就是他的輸入。"""
        self.d[fid] = {"value": value, "text": text, "label": label, "formula": "", "inputs": [],
                       "evidence": [{"doc_id": "INPUT", "doc_code": None, "title": "貴公司填寫", "page": 1, "image": None, "ratio": 0, "field": fid, "label": label, "value": text, "bbox": None}]}
        return fid

    def m(self, fid: str, text: str | None = None) -> str:
        return f"⟦{text if text is not None else self.d[fid]['text']}|{fid}⟧"

    def __getitem__(self, fid: str):
        return self.d[fid]["value"]

    def sources(self, fid: str, _seen: frozenset = frozenset()) -> list[dict]:
        if fid in _seen or fid not in self.d:
            return []
        f = self.d[fid]
        out = list(f["evidence"])
        for i in f["inputs"]:
            out += self.sources(i, _seen | {fid})
        uniq: dict[tuple, dict] = {}
        for e in out:
            uniq.setdefault((e["doc_id"], e["field"]), e)
        return list(uniq.values())

    def public(self, fids: set[str]) -> dict[str, dict]:
        """要給前端的 fact（含算式裡提到的）。"""
        todo, out = list(fids), {}
        while todo:
            fid = todo.pop()
            if fid in out or fid not in self.d:
                continue
            f = self.d[fid]
            out[fid] = {"text": f["text"], "label": f["label"], "formula": f["formula"], "evidence": [_key(e) for e in self.sources(fid)]}
            todo += used(f["formula"])
        return out

    def link(self, text: str, prefer: set[str] = frozenset()) -> tuple[str, list[str]]:
        """把模型文字裡帶單位的數字對回 fact。回 (加標記的文字, 對不到的數字)。"""
        index: dict[str, list[str]] = {}
        for fid, f in self.d.items():
            for v in _variants(f):
                index.setdefault(v, []).append(fid)
        miss: list[str] = []

        def rep(m: re.Match) -> str:
            hits = index.get(_norm(m.group(1) + (m.group(2) or m.group(3))))
            if not hits:
                miss.append(m.group(0))
                return m.group(0)
            fid = next((h for h in hits if h in prefer), hits[0])
            return f"⟦{m.group(0)}|{fid}⟧"

        return _LINK.sub(rep, plain(text)), miss


def _key(e: dict) -> str:
    """出處的引用鍵：憑證用 doc_id#field（位置在 /api/sources），使用者輸入直接帶標籤與值。"""
    return f"INPUT#{e['label']}#{e['value']}" if e["doc_id"] == "INPUT" else f"{e['doc_id']}#{e['field']}"


def _norm(s: str) -> str:
    s = s.replace(",", "").replace(" ", "").replace("萬元", "萬").replace("％", "%").lstrip("+-−")
    m = re.match(r"(\d+(?:\.\d+)?)(.*)", s)
    return f"{float(m.group(1)):g}{m.group(2)}" if m else s


def _variants(f: dict) -> set[str]:
    out = {_norm(m.group(1) + m.group(2)) for m in _UNIT.finditer(f["text"])}
    v = f["value"]
    if isinstance(v, (int, float)) and not isinstance(v, bool) and ("萬" in f["text"] or "元" in f["text"]):
        out |= {f"{v:g}元", f"{float(f'{v:.0f}'):g}元", f"{round(v / 10000):g}萬", f"{round(v / 10000, 1):g}萬", _norm(f"{v:.0f}元")}
    if isinstance(v, float) and "%" in f["text"]:
        out |= {f"{round(abs(v) * 100):g}%", f"{round(abs(v) * 100, 1):g}%"}
    return out
