"""知識庫檢索的對外入口：search(query, category=None, audience=None) -> SearchResult。

流程（README 10.3，做法參考 ballast backend/app/retrieval/hybrid.py）：
  query → 正規化、斷詞（去掉問句常用詞）
  → 召回 1：BM25 前 BM25_TOP 段
  → 召回 2：query 含代碼時，代碼精確比對前 CODE_TOP 段
  → （P1，F-16）召回 3：向量相似度（還沒做）
  → RRF 融合（k=60）→ 取前 TOP_K 段
  → 找不到判斷：沒有代碼命中、而且 BM25 第一名的「查詢詞覆蓋率」低於 NOT_FOUND_COVERAGE → not_found

查詢詞覆蓋率＝第一名段落含有的查詢詞 idf 總和 ÷ 查詢詞 idf 總和。分母不算「知識庫沒出現過、但兩個字都
在知識庫出現過」的二字詞：這種多半是跨詞雜訊（例如「申請信貸」的「請信」）；有字從沒出現過的詞
（例如「汽車」的「汽」、「黃金」的「黃」）才是真的缺，照算。不用 BM25 原始分數當門檻，是因為原始分數
會隨問題長短變化，同一個門檻對長短問題不公平。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from ..config import load_settings
from .chunker import Passage, chunk_document
from .index import BM25Index, CodeIndex
from .loader import KBDocument, load_documents
from .rrf import RRF_K, rrf_fuse
from .text import extract_codes, tokenize

TOP_K = 5                    # 工程預設：最後給模型幾段
BM25_TOP = 20                # 工程預設
CODE_TOP = 10                # 工程預設
# 工程預設：BM25 第一名段落含有的查詢詞 idf 總和 ÷ 查詢詞 idf 總和。用 data/kb_golden.jsonl 校準
# （T-HN-010 recall@5 ≥ 90%、T-HN-011 三題無答案都 not_found）。
# 2026-12-03 換成 35 份財管文件後重新校準：有答案的 27 題覆蓋率最低 0.664（G01）、無答案 3 題最高 0.457
# （G29 紅利點數），取 0.5（偏向有答案那側留餘裕：換句話問的規定題實測有 0.525～0.536 的，寧可多答、
# 不要誤判找不到）。已知漏網：「海外房地產代辦」0.573、「複委託手續費」0.518 會被當成找得到，
# 因為缺的詞（房地產、複委託）的字個別都出現過，被當成跨詞雜訊排除在分母外。
NOT_FOUND_COVERAGE = 0.5


@dataclass
class SearchResult:
    query: str
    status: str                       # ok / not_found
    passages: list[Passage] = field(default_factory=list)
    coverage: float = 0.0
    bm25_hits: list[str] = field(default_factory=list)
    code_hits: list[str] = field(default_factory=list)

    @property
    def ids(self) -> list[str]:
        return [p.id for p in self.passages]


class KnowledgeBase:
    def __init__(self, documents: list[KBDocument]):
        self.documents = documents
        self.passages: list[Passage] = [p for d in documents for p in chunk_document(d)]
        self.by_id = {p.id: p for p in self.passages}
        self.bm25 = BM25Index(self.passages)
        self.codes = CodeIndex(self.passages)
        self.categories = sorted({d.category for d in documents})
        self.audiences = sorted({a for d in documents for a in d.audience})
        self.chars = set("".join(p.text_index for p in self.passages))

    @classmethod
    def from_dirs(cls, *dirs: Path) -> "KnowledgeBase":
        return cls(load_documents(*dirs))

    def coverage(self, terms: list[str], passage_id: str) -> float:
        unique = [t for t in dict.fromkeys(terms)
                  if self.bm25.df.get(t) or not all(c in self.chars for c in t)]
        total = sum(self.bm25.idf(t) for t in unique)
        if not total:
            return 0.0
        return sum(self.bm25.idf(t) for t in unique if self.bm25.contains(passage_id, t)) / total

    def search(self, query: str, category: str | None = None, audience: str | None = None,
               top_k: int = TOP_K) -> SearchResult:
        # 不認得的分類／對象就忽略，避免模型給錯分類時整個搜不到
        allowed_list = [p for p in self.passages
                        if (category not in self.categories or p.category == category)
                        and (audience not in self.audiences or audience in p.audience)]
        allowed = {p.id for p in allowed_list}
        terms = tokenize(query, drop_stop=True)
        bm25 = [pid for pid, _ in self.bm25.search(terms, allowed, BM25_TOP)]
        codes = self.codes.search(extract_codes(query), allowed, CODE_TOP)
        fused = rrf_fuse([bm25, codes], k=RRF_K, limit=top_k)
        coverage = self.coverage(terms, bm25[0]) if bm25 else 0.0
        found = bool(codes) or (bool(bm25) and coverage >= NOT_FOUND_COVERAGE)
        return SearchResult(
            query=query, status="ok" if found else "not_found",
            passages=[self.by_id[pid] for pid in fused] if found else [],
            coverage=round(coverage, 3), bm25_hits=bm25, code_hits=codes,
        )


_override: KnowledgeBase | None = None


@lru_cache(maxsize=1)
def _default_kb() -> KnowledgeBase:
    return KnowledgeBase.from_dirs(load_settings().kb_dir)


def get_kb() -> KnowledgeBase:
    return _override or _default_kb()


def set_kb(kb: KnowledgeBase | None) -> None:
    """測試用：換成別的知識庫（例如加上注入測試文件）；傳 None 還原。"""
    global _override
    _override = kb


def search(query: str, category: str | None = None, audience: str | None = None) -> SearchResult:
    return get_kb().search(query, category, audience)


# ---- 執行時加入／移除文件（F-172：發布的研究月報進知識庫；不寫回 data/kb/，重置 Demo 時移除） ----
_runtime_docs: dict[str, KBDocument] = {}
_runtime_base: KnowledgeBase | None = None     # 加第一份執行時文件之前的知識庫（可能是測試換上的 set_kb）
_runtime_prev_override: KnowledgeBase | None = None


def add_runtime_document(doc: KBDocument) -> KnowledgeBase:
    """把一份文件加進目前的知識庫（同 doc_id 會取代）。回傳新的知識庫；之後 get_kb()／search_bank_docs 都搜得到。"""
    global _runtime_base, _runtime_prev_override
    if not _runtime_docs:
        _runtime_prev_override = _override
        _runtime_base = get_kb()
    _runtime_docs[doc.doc_id] = doc
    return _rebuild_runtime()


def remove_runtime_document(doc_id: str) -> bool:
    """移除執行時加入的文件；沒有這份回 False。全部移除後回到加入前的知識庫（git 裡的 data/kb 不受影響）。"""
    global _runtime_base, _runtime_prev_override
    if doc_id not in _runtime_docs:
        return False
    del _runtime_docs[doc_id]
    if _runtime_docs:
        _rebuild_runtime()
    else:
        set_kb(_runtime_prev_override)
        _runtime_base, _runtime_prev_override = None, None
    return True


def clear_runtime_documents() -> None:
    """重置 Demo 用：移除所有執行時加入的文件。"""
    for doc_id in list(_runtime_docs):
        remove_runtime_document(doc_id)


def runtime_document_ids() -> list[str]:
    return sorted(_runtime_docs)


def _rebuild_runtime() -> KnowledgeBase:
    base = _runtime_base or _default_kb()
    docs = [d for d in base.documents if d.doc_id not in _runtime_docs] + list(_runtime_docs.values())
    kb = KnowledgeBase(sorted(docs, key=lambda d: d.doc_id))
    set_kb(kb)
    return kb
