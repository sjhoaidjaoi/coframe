"""Exact one-to-one matching with frozen cardinality and score priorities."""

from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction


@dataclass(frozen=True, slots=True)
class Candidate:
    left: int
    right: int
    cost: Fraction


@dataclass(frozen=True, slots=True)
class Match:
    left: int
    right: int
    cost: Fraction


@dataclass(slots=True)
class _Arc:
    target: int
    reverse: int
    cost: tuple[Fraction, int]
    available: bool = True


def _connect(graph: list[list[_Arc]], source: int, target: int, cost: tuple[Fraction, int]) -> _Arc:
    forward = _Arc(target, len(graph[target]), cost)
    reverse = _Arc(source, len(graph[source]), (-cost[0], -cost[1]), False)
    graph[source].append(forward)
    graph[target].append(reverse)
    return forward


def _augment(graph: list[list[_Arc]], sink: int) -> bool:
    """Find the cheapest residual path, including rematching through reverse arcs."""

    distances: dict[int, tuple[Fraction, int]] = {0: (Fraction(0), 0)}
    previous: dict[int, tuple[int, int]] = {}
    for _ in range(len(graph) - 1):
        changed = False
        for node, arcs in enumerate(graph):
            if node not in distances or node == sink:
                continue
            cost_so_far, tie_so_far = distances[node]
            for index, arc in enumerate(arcs):
                if not arc.available or arc.target == 0:
                    continue
                candidate = (cost_so_far + arc.cost[0], tie_so_far + arc.cost[1])
                if arc.target not in distances or candidate < distances[arc.target]:
                    distances[arc.target] = candidate
                    previous[arc.target] = node, index
                    changed = True
        if not changed:
            break
    if sink not in previous:
        return False
    target = sink
    while target != 0:
        source, index = previous[target]
        arc = graph[source][index]
        arc.available = False
        graph[target][arc.reverse].available = True
        target = source
    return True


def match_candidates(
    left_count: int,
    right_count: int,
    candidates: list[Candidate],
) -> list[Match]:
    """Maximize match count, then minimize total cost, then prefer stable index order."""

    if left_count < 0 or right_count < 0:
        raise ValueError("Match side counts must be nonnegative")
    pairs = [(item.left, item.right) for item in candidates]
    if len(pairs) != len(set(pairs)):
        raise ValueError("Matching candidates contain a duplicate pair")
    if any(item.left < 0 or item.left >= left_count for item in candidates) or any(
        item.right < 0 or item.right >= right_count for item in candidates
    ):
        raise ValueError("Matching candidate index is outside its side")
    ordered = sorted(candidates, key=lambda item: (item.left, item.right))
    if not ordered:
        return []
    offset = left_count + 1
    sink = offset + right_count
    graph: list[list[_Arc]] = [[] for _ in range(sink + 1)]
    for index in range(left_count):
        _connect(graph, 0, index + 1, (Fraction(0), 0))
    for index in range(right_count):
        _connect(graph, offset + index, sink, (Fraction(0), 0))
    arcs: list[tuple[Candidate, _Arc]] = []
    for order, candidate in enumerate(ordered):
        # Earlier stable pairs decide only after total cardinality and total cost tie.
        preference = -(1 << (len(ordered) - order - 1))
        arc = _connect(
            graph,
            candidate.left + 1,
            offset + candidate.right,
            (candidate.cost, preference),
        )
        arcs.append((candidate, arc))
    while _augment(graph, sink):
        pass
    return [
        Match(candidate.left, candidate.right, candidate.cost)
        for candidate, arc in arcs
        if not arc.available
    ]
