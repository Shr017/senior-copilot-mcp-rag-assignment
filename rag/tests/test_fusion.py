"""Tests for reciprocal rank fusion."""

import pytest

from rag.retrieval.fusion import reciprocal_rank_fusion


def test_fusion_sums_reciprocal_ranks_across_rankings() -> None:
    fused = reciprocal_rank_fusion([["a", "b", "c"], ["b", "a", "d"]], k=60)

    assert fused["a"] == pytest.approx(1 / 61 + 1 / 62)
    assert fused["b"] == pytest.approx(1 / 62 + 1 / 61)
    assert fused["c"] == pytest.approx(1 / 63)
    assert fused["d"] == pytest.approx(1 / 63)


def test_fusion_ranks_an_item_found_by_both_above_one_found_once() -> None:
    fused = reciprocal_rank_fusion([["only_dense", "both"], ["both"]])

    assert list(fused) == ["both", "only_dense"]


def test_fusion_orders_ties_by_identifier() -> None:
    fused = reciprocal_rank_fusion([["b"], ["a"]])

    assert list(fused) == ["a", "b"]


def test_fusion_of_no_rankings_is_empty() -> None:
    assert reciprocal_rank_fusion([]) == {}
    assert reciprocal_rank_fusion([[], []]) == {}


def test_fusion_rejects_non_positive_constant() -> None:
    with pytest.raises(ValueError, match="k must be positive"):
        reciprocal_rank_fusion([["a"]], k=0)
