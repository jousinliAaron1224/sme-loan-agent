"""Reciprocal Rank Fusion (k=60), ported from ballast backend/app/retrieval/rrf.py.

照抄 ballast，只把型別從 uuid.UUID 改成 str（這裡的項目是段落引用 ID）。
"""

RRF_K = 60


def rrf_scores(rankings: list[list[str]], k: int = RRF_K) -> dict[str, float]:
    scores: dict[str, float] = {}
    for ranking in rankings:
        for rank, item in enumerate(ranking, start=1):
            scores[item] = scores.get(item, 0.0) + 1.0 / (k + rank)
    return scores


def rrf_fuse(rankings: list[list[str]], k: int = RRF_K, limit: int = 50) -> list[str]:
    scores = rrf_scores(rankings, k)
    # Ties: the better single rank wins, then the earlier list, so the result
    # never depends on set or dict order.
    best: dict[str, tuple[int, int]] = {}
    for list_no, ranking in enumerate(rankings):
        for rank, item in enumerate(ranking):
            best[item] = min(best.get(item, (rank, list_no)), (rank, list_no))
    return sorted(scores, key=lambda item: (-scores[item], best[item]))[:limit]
