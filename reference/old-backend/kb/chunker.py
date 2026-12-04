"""依 Markdown 標題結構切段（做法參考 ballast backend/app/pipeline/chunker.py）。

規則：
- 新標題一定開新段；同一標題底下的文字與表格合併，直到下一塊會超過 MAX_CHARS 才開新段。
- 表格不切開：一整張表放進同一段；整張表本身就超過上限時，每幾列一組，每組重複「表格：表名」與表頭。
- 單一文字塊超過上限時硬切，前後重疊 OVERLAP_CHARS。
- 每份文件開頭的虛構資料聲明（> 本文件為…）每份都一樣，不切成段（同 ballast 不切頁首頁尾）。
- 建索引用的文字＝「文件名 > 章節路徑」＋換行＋內文；顯示時只給內文。
- 代碼從建索引用的文字抽（含文件名）：商品說明書的文件名有商品代號（例如「WP-007 示範…商品說明書」），
  所以每一段都對得到 WP-007，不只內文剛好寫到代號的那幾段。
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .loader import KBDocument
from .text import extract_codes

MAX_CHARS = 500       # 工程預設：每段內文上限（字元數）
OVERLAP_CHARS = 50    # 工程預設：硬切時的重疊
PREFIX_HEADINGS = 3   # 前綴只放最內層三層標題（ballast 同）
DISCLAIMER = "> 本文件為"

_HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")


@dataclass
class Passage:
    id: str                 # 引用 ID：<doc_id>-<段號兩位數>，例如 KB-POL-02-03、KB-PROD-WP007-02
    doc_id: str
    title: str
    category: str
    audience: list[str]
    version: str
    effective_date: str
    heading_path: list[str]
    kind: str               # text / table / mixed / table_rowgroup / text_split
    text: str               # 內文（顯示用）
    text_index: str         # 前綴＋內文（建索引用）
    codes: list[str] = field(default_factory=list)

    def public(self) -> dict:
        return {
            "id": self.id, "doc_id": self.doc_id, "title": self.title, "category": self.category,
            "version": self.version, "effective_date": self.effective_date,
            "section": " > ".join(self.heading_path), "text": self.text,
        }


@dataclass
class _Block:
    kind: str   # text / table
    lines: list[str]
    heading_path: list[str]

    @property
    def text(self) -> str:
        return "\n".join(self.lines)


def prefix(title: str, heading_path: list[str]) -> str:
    return " > ".join([title, *heading_path[-PREFIX_HEADINGS:]])


def _blocks(body: str) -> list[_Block]:
    blocks: list[_Block] = []
    path: list[tuple[int, str]] = []
    current: _Block | None = None

    def close() -> None:
        nonlocal current
        if current and any(l.strip() for l in current.lines):
            blocks.append(current)
        current = None

    for line in body.splitlines():
        m = _HEADING.match(line)
        if m:
            close()
            level = len(m.group(1))
            path = [(lv, t) for lv, t in path if lv < level] + [(level, m.group(2))]
            blocks.append(_Block("heading", [], [t for _, t in path]))
            continue
        if not line.strip():
            close()
            continue
        if line.startswith(DISCLAIMER):
            continue
        kind = "table" if line.lstrip().startswith("|") else "text"
        if current is None or current.kind != kind:
            close()
            current = _Block(kind, [], [t for _, t in path])
        current.lines.append(line)
    close()
    return blocks


def _table_name(block: _Block) -> str:
    return block.heading_path[-1] if block.heading_path else "表格"


def _split_table(block: _Block) -> list[str]:
    header, rows = block.lines[:2], block.lines[2:]
    head = [f"表格：{_table_name(block)}", *header]
    groups: list[list[str]] = []
    current: list[str] = []
    for row in rows:
        if current and len("\n".join(head + current + [row])) > MAX_CHARS:
            groups.append(current)
            current = []
        current.append(row)
    if current:
        groups.append(current)
    return ["\n".join(head + g) for g in groups]


def _hard_split(text: str) -> list[str]:
    pieces, start = [], 0
    while start < len(text):
        end = min(start + MAX_CHARS, len(text))
        pieces.append(text[start:end])
        if end >= len(text):
            break
        start = end - OVERLAP_CHARS
    return pieces


def chunk_document(doc: KBDocument) -> list[Passage]:
    out: list[Passage] = []

    def emit(kind: str, text: str, heading_path: list[str]) -> None:
        text = text.strip()
        if not text:
            return
        index_text = f"{prefix(doc.title, heading_path)}\n{text}"
        out.append(Passage(
            id=f"{doc.doc_id}-{len(out) + 1:02d}", doc_id=doc.doc_id, title=doc.title,
            category=doc.category, audience=list(doc.audience), version=doc.version,
            effective_date=doc.effective_date, heading_path=list(heading_path), kind=kind,
            text=text, text_index=index_text,
            codes=extract_codes(index_text),
        ))

    pending: list[_Block] = []

    def flush() -> None:
        if pending:
            kinds = {b.kind for b in pending}
            kind = "mixed" if len(kinds) > 1 else pending[0].kind
            emit(kind, "\n\n".join(b.text for b in pending), pending[0].heading_path)
            pending.clear()

    for block in _blocks(doc.body):
        if block.kind == "heading":
            flush()
            continue
        size = len(block.text)
        if size > MAX_CHARS:
            flush()
            if block.kind == "table":
                for piece in _split_table(block):
                    emit("table_rowgroup", piece, block.heading_path)
            else:
                for piece in _hard_split(block.text):
                    emit("text_split", piece, block.heading_path)
            continue
        if pending and len("\n\n".join([*(b.text for b in pending), block.text])) > MAX_CHARS:
            flush()
        pending.append(block)
    flush()
    return out
