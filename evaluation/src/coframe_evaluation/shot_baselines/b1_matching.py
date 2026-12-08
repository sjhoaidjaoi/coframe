"""Exact one-to-one hard-cut matching for the frozen B1 scoring protocol."""

from dataclasses import dataclass
from fractions import Fraction


@dataclass(frozen=True, slots=True)
class Cut:
    key: str
    time: Fraction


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
    """Find the cheapest residual path, including rematching via reverse arcs."""
    distances: dict[int, tuple[Fraction, int]] = {0: (Fraction(0), 0)}
    previous: dict[int, tuple[int, int]] = {}
    for _ in range(len(graph) - 1):
        changed = False
        for node, arcs in enumerate(graph):
            if node not in distances or node == sink:
                continue
            time, tie = distances[node]
            for index, arc in enumerate(arcs):
                if not arc.available or arc.target == 0:
                    continue
                cost = (time + arc.cost[0], tie + arc.cost[1])
                if arc.target not in distances or cost < distances[arc.target]:
                    distances[arc.target] = cost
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


def match_cuts(
    predictions: list[Cut], references: list[Cut], tolerance: Fraction
) -> list[tuple[Cut, Cut]]:
    """Maximize match count, then minimize exact error, then order pairs by stable IDs."""
    if tolerance < 0:
        raise ValueError("Tolerance must be nonnegative")
    if len({cut.key for cut in predictions}) != len(predictions) or (
        len({cut.key for cut in references}) != len(references)
    ):
        raise ValueError("Duplicate cut ID")
    predictions = sorted(predictions, key=lambda cut: cut.key)
    references = sorted(references, key=lambda cut: cut.key)
    candidates = [
        (i, j, error)
        for i, predicted in enumerate(predictions)
        for j, reference in enumerate(references)
        if (error := abs(predicted.time - reference.time)) <= tolerance
    ]
    if not candidates:
        return []
    offset = len(predictions) + 1
    sink = offset + len(references)
    graph: list[list[_Arc]] = [[] for _ in range(sink + 1)]
    for i in range(len(predictions)):
        _connect(graph, 0, i + 1, (Fraction(0), 0))
    for j in range(len(references)):
        _connect(graph, offset + j, sink, (Fraction(0), 0))
    arcs = []
    for order, (i, j, error) in enumerate(candidates):
        # Each earlier pair outweighs all later pairs, but only after total error ties.
        preference = -(1 << (len(candidates) - order - 1))
        arc = _connect(graph, i + 1, offset + j, (error, preference))
        arcs.append((i, j, arc))
    while _augment(graph, sink):
        pass
    return [(predictions[i], references[j]) for i, j, arc in arcs if not arc.available]
