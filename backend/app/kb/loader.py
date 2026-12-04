"""讀取知識庫 Markdown 檔與 front matter（手寫解析，不用 PyYAML）。"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

REQUIRED_FIELDS = ("doc_id", "title", "category", "audience", "version", "effective_date")


class KBFormatError(ValueError):
    pass


@dataclass
class KBDocument:
    doc_id: str
    title: str
    category: str
    audience: list[str]
    version: str
    effective_date: str
    body: str          # front matter 之後的 Markdown 全文
    path: str          # 相對於知識庫資料夾的檔名


def _value(raw: str) -> str | list[str]:
    raw = raw.strip()
    if raw.startswith("[") and raw.endswith("]"):
        return [v.strip().strip("'\"") for v in raw[1:-1].split(",") if v.strip()]
    return raw.strip("'\"")


def parse_document(text: str, path: str = "") -> KBDocument:
    lines = text.lstrip("﻿").splitlines()
    if not lines or lines[0].strip() != "---":
        raise KBFormatError(f"{path}：缺少 front matter（第一行要是 ---）")
    try:
        end = next(i for i in range(1, len(lines)) if lines[i].strip() == "---")
    except StopIteration:
        raise KBFormatError(f"{path}：front matter 沒有結束的 ---") from None
    meta: dict[str, str | list[str]] = {}
    for line in lines[1:end]:
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        key, sep, raw = line.partition(":")
        if not sep:
            raise KBFormatError(f"{path}：front matter 這行看不懂：{line!r}")
        meta[key.strip()] = _value(raw)
    missing = [f for f in REQUIRED_FIELDS if not meta.get(f)]
    if missing:
        raise KBFormatError(f"{path}：front matter 缺欄位 {missing}")
    audience = meta["audience"]
    return KBDocument(
        doc_id=str(meta["doc_id"]),
        title=str(meta["title"]),
        category=str(meta["category"]),
        audience=audience if isinstance(audience, list) else [audience],
        version=str(meta["version"]),
        effective_date=str(meta["effective_date"]),
        body="\n".join(lines[end + 1:]).strip() + "\n",
        path=path,
    )


def load_documents(*dirs: Path) -> list[KBDocument]:
    docs: list[KBDocument] = []
    for d in dirs:
        for p in sorted(Path(d).glob("*.md")):
            docs.append(parse_document(p.read_text(encoding="utf-8"), p.name))
    ids = [d.doc_id for d in docs]
    dup = sorted({i for i in ids if ids.count(i) > 1})
    if dup:
        raise KBFormatError(f"doc_id 重複：{dup}")
    return sorted(docs, key=lambda d: d.doc_id)
