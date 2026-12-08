from __future__ import annotations

from fractions import Fraction
from itertools import combinations, permutations

from coframe_evaluation.shot_dataset.exact_matching import Candidate, match_candidates


def _best_exhaustive(
    left_count: int, right_count: int, candidates: list[Candidate]
) -> tuple[int, Fraction]:
    available = {(item.left, item.right): item.cost for item in candidates}
    best = (0, Fraction(0))
    for size in range(1, min(left_count, right_count) + 1):
        options = []
        for left in combinations(range(left_count), size):
            for right in permutations(range(right_count), size):
                if all(
                    (left_index, right_index) in available
                    for left_index, right_index in zip(left, right, strict=True)
                ):
                    options.append(
                        Fraction(
                            sum(
                                available[(left_index, right_index)]
                                for left_index, right_index in zip(left, right, strict=True)
                            )
                        )
                    )
        if options:
            best = (size, min(options))
    return best


def test_matching_maximizes_cardinality_before_cost() -> None:
    candidates = [
        Candidate(0, 0, Fraction(5, 100)),
        Candidate(1, 0, Fraction(4, 100)),
        Candidate(1, 1, Fraction(9, 100)),
    ]
    matches = match_candidates(2, 2, candidates)
    assert len(matches) == 2
    assert {(item.left, item.right) for item in matches} == {(0, 0), (1, 1)}
    assert sum((item.cost for item in matches), Fraction(0)) == Fraction(14, 100)


def test_matching_minimizes_total_cost_against_exhaustive_oracle() -> None:
    for values in permutations((1, 2, 3, 4), 4):
        candidates = [
            Candidate(0, 0, Fraction(values[0])),
            Candidate(0, 1, Fraction(values[1])),
            Candidate(1, 0, Fraction(values[2])),
            Candidate(1, 1, Fraction(values[3])),
        ]
        expected_cardinality, expected_cost = _best_exhaustive(2, 2, candidates)
        matches = match_candidates(2, 2, candidates)
        assert len(matches) == expected_cardinality
        assert sum((item.cost for item in matches), Fraction(0)) == expected_cost
