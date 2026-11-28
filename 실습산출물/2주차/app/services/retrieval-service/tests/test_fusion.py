"""RRF 계산 — score = Σ 1/(k_rrf + rank)."""

import pytest

from retrieval_service.fusion import rrf_fuse


def test_rrf_scores_match_formula():
    fused = rrf_fuse({"bm25": ["a", "b", "c"], "vector": ["b", "a", "d"]}, k_rrf=60)
    by_id = {f.chunk_id: f for f in fused}
    assert by_id["a"].score_rrf == pytest.approx(1 / 61 + 1 / 62)
    assert by_id["b"].score_rrf == pytest.approx(1 / 62 + 1 / 61)
    assert by_id["c"].score_rrf == pytest.approx(1 / 63)
    assert by_id["d"].score_rrf == pytest.approx(1 / 63)
    assert by_id["a"].ranks == {"bm25": 1, "vector": 2}


def test_rrf_order_and_top_k():
    fused = rrf_fuse({"bm25": ["x", "y"], "vector": ["y", "z"]}, k_rrf=60, top_k=2)
    assert [f.chunk_id for f in fused] == ["y", "x"]  # 두 리스트에 다 있는 y 가 1위


def test_rrf_tie_break_prefers_more_lists_then_best_rank():
    # a: 두 리스트 3위씩 = 2/63 ≈ 0.03175, b: 한 리스트 1위 = 1/61 ≈ 0.01639 → a 우선
    fused = rrf_fuse({"bm25": ["b", "x", "a"], "vector": ["y", "z", "a"]})
    assert fused[0].chunk_id == "a"
    # 동점(c, d 모두 한 리스트 1위)은 chunk_id 순
    fused = rrf_fuse({"bm25": ["d"], "vector": ["c"]})
    assert [f.chunk_id for f in fused] == ["c", "d"]


def test_rrf_duplicate_in_same_list_counts_once():
    fused = rrf_fuse({"bm25": ["a", "a", "b"]})
    by_id = {f.chunk_id: f for f in fused}
    assert by_id["a"].score_rrf == pytest.approx(1 / 61)
    assert by_id["b"].ranks == {"bm25": 2}


def test_rrf_empty_and_invalid_k():
    assert rrf_fuse({"bm25": [], "vector": []}) == []
    with pytest.raises(ValueError):
        rrf_fuse({"bm25": ["a"]}, k_rrf=-1)
