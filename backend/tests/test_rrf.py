"""T-HN-015 RRF 融合（照 ballast rrf.py 的行為）。"""
import random

from app.kb.rrf import RRF_K, rrf_fuse, rrf_scores


def test_T_HN_015_score_is_sum_of_reciprocal_ranks():
    scores = rrf_scores([["a", "b"], ["b", "c"]])
    assert scores["a"] == 1 / (RRF_K + 1)
    assert scores["b"] == 1 / (RRF_K + 2) + 1 / (RRF_K + 1)
    assert scores["c"] == 1 / (RRF_K + 2)
    assert rrf_fuse([["a", "b"], ["b", "c"]]) == ["b", "a", "c"]


def test_T_HN_015_ties_prefer_better_single_rank_then_earlier_list():
    # x、y 分數相同（各自在一個清單第 1 名）→ 先出現在前面清單的優先
    assert rrf_fuse([["x"], ["y"]]) == ["x", "y"]
    assert rrf_fuse([["y"], ["x"]]) == ["y", "x"]
    # p 在清單 0 第 2 名、q 在清單 1 第 2 名，分數相同 → 同樣名次比清單順序
    assert rrf_fuse([["a", "p"], ["b", "q"]]) == ["a", "b", "p", "q"]


def test_T_HN_015_result_independent_of_names_and_hash_order():
    """把每個項目換成隨機名字（dict／set 的雜湊順序跟著變），排出來的位置要完全一樣。"""
    rankings = [[f"d{i}" for i in random.Random(1).sample(range(30), 20)],
                [f"d{i}" for i in random.Random(2).sample(range(30), 20)],
                [f"d{i}" for i in range(0, 30, 3)]]
    expected = rrf_fuse(rankings, limit=50)
    for seed in range(5):
        rng = random.Random(seed)
        names = {f"d{i}": f"x{rng.random()}" for i in range(30)}
        renamed = [[names[item] for item in r] for r in rankings]
        assert rrf_fuse(renamed, limit=50) == [names[item] for item in expected]
    assert rrf_fuse(rankings, limit=3) == expected[:3]
