"""文件文字擷取（F-103、F-126）：PDF 用 pypdf 逐頁抽文字，Word 用標準函式庫 zipfile，貼上的文字直接分頁。

- 頁碼＝list 索引＋1。沒有文字層的 PDF 與圖片：這裡不處理（回空頁），由工具 extract_text 經 LLM 閘道看圖
  （F-31 的路徑；mock 回 fixture）。範例案件的圖片直接讀 data/compliance/samples/fixtures/ 的擷取結果。
- 不 import LLM 閘道或模型 SDK（T-HN-077）。

fixture 格式（假設，合併時跟子代理 ① 對齊）：samples/fixtures/<檔名或案號>.json，內容
  {"pages": ["第 1 頁文字", ...]}；也接受 {"text": "…"}（用 split_text 分頁）或直接是字串陣列。
  依序找：<案號>.json、<檔名>.json、<檔名去副檔名>.json、<案號>_extract.json、<檔名去副檔名>_extract.json。
"""
from __future__ import annotations

import json
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".tif", ".tiff"}
TEXT_EXT = {".txt", ".md"}
_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def file_kind(name: str) -> str:
    """pdf／image／docx／text（ReviewCase.file_kind 用；docx 也當 text 顯示）。"""
    ext = Path(name or "").suffix.lower()
    if ext == ".pdf":
        return "pdf"
    if ext in IMAGE_EXT:
        return "image"
    if ext == ".docx":
        return "docx"
    return "text"


def extract_pdf(path: str | Path) -> list[str]:
    """pypdf 逐頁抽文字（頁碼＝索引＋1）；沒有文字層的頁回空字串。"""
    from pypdf import PdfReader  # 延後載入：沒裝 pypdf 時 app 也能啟動，只有抽 PDF 會失敗
    reader = PdfReader(str(path))
    pages = []
    for page in reader.pages:
        try:
            pages.append(page.extract_text() or "")
        except Exception:  # 單頁壞掉不影響其他頁
            pages.append("")
    return pages


def has_text(pages: list[str]) -> bool:
    return any((p or "").strip() for p in pages or [])


def split_text(text: str) -> list[str]:
    """貼上的文字 → 一頁；有換頁字元（\\f）就依它分頁。換行統一成 \\n。"""
    text = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    parts = text.split("\f")
    pages = [p.strip("\n") for p in parts]
    while len(pages) > 1 and not pages[-1].strip():
        pages.pop()
    return pages or [""]


def extract_docx(path: str | Path) -> list[str]:
    """.docx：讀 word/document.xml，段落一行；遇到分頁符號（w:br type=page）換頁。"""
    with zipfile.ZipFile(str(path)) as z:
        xml = z.read("word/document.xml")
    root = ET.fromstring(xml)
    pages: list[list[str]] = [[]]
    for para in root.iter(f"{_W}p"):
        line: list[str] = []
        for node in para.iter():
            if node.tag == f"{_W}t":
                line.append(node.text or "")
            elif node.tag == f"{_W}tab":
                line.append("\t")
            elif node.tag == f"{_W}br" and node.get(f"{_W}type") == "page":
                pages[-1].append("".join(line))
                line = []
                pages.append([])
        pages[-1].append("".join(line))
    out = ["\n".join(lines).strip("\n") for lines in pages]
    while len(out) > 1 and not out[-1].strip():
        out.pop()
    return out


def read_fixture(path: str | Path) -> list[str] | None:
    try:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if isinstance(raw, list):
        return [str(x) for x in raw]
    if isinstance(raw, dict):
        if isinstance(raw.get("pages"), list):
            return [p if isinstance(p, str) else str((p or {}).get("text", "")) for p in raw["pages"]]
        if isinstance(raw.get("text"), str):
            return split_text(raw["text"])
    return None


def fixture_pages(fixtures_dir: Path, case_id: str, filename: str) -> list[str] | None:
    stem = Path(filename).stem if filename else ""
    names = [f"{case_id}.json", f"{filename}.json", f"{stem}.json", f"{case_id}_extract.json", f"{stem}_extract.json"]
    for n in names:
        if n and n != ".json" and (fixtures_dir / n).is_file():
            pages = read_fixture(fixtures_dir / n)
            if pages is not None:
                return pages
    return None


def extract_file(path: str | Path, kind: str | None = None) -> list[str]:
    """依副檔名抽文字：pdf／docx／text；圖片回 []（要經閘道看圖）。PDF 沒文字層也回原本的空頁。"""
    path = Path(path)
    kind = kind or file_kind(path.name)
    if kind == "pdf":
        return extract_pdf(path)
    if kind == "docx":
        return extract_docx(path)
    if kind == "image":
        return []
    return split_text(path.read_text(encoding="utf-8", errors="replace"))


def sample_pages(case_id: str, data_dir: str | Path | None = None) -> list[str]:
    """data/compliance/ 範例案件的文字（v1）：PDF 抽文字（沒有文字層改讀 fixture）；圖片讀 fixture；
    cases.json 裡直接寫 pages／text 的用它。找不到案件或檔案 → []（不讓 app 啟動失敗）。"""
    from .store import compliance_dir
    folder = Path(data_dir) if data_dir else compliance_dir()
    entry = _case_entry(folder, case_id)
    if entry is None:
        return []
    if isinstance(entry.get("pages"), list):
        return [str(p) for p in entry["pages"]]
    if isinstance(entry.get("text"), str):
        return split_text(entry["text"])
    filename = str(entry.get("file") or "")
    fixtures = folder / "samples" / "fixtures"
    path = folder / "samples" / filename if filename else None
    if path is not None and not path.is_file() and (folder / filename).is_file():
        path = folder / filename
    kind = file_kind(filename)
    pages: list[str] = []
    if path is not None and path.is_file() and kind != "image":
        try:
            pages = extract_file(path, kind)
        except Exception:
            pages = []
    if not has_text(pages):
        pages = fixture_pages(fixtures, case_id, Path(filename).name) or pages
    return pages


def _case_entry(folder: Path, case_id: str) -> dict | None:
    path = folder / "cases.json"
    if not path.is_file():
        return None
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except ValueError:
        return None
    items = raw.get("items") if isinstance(raw, dict) else raw
    for c in items or []:
        if isinstance(c, dict) and c.get("case_id") == case_id:
            return c
    return None

