"""Robust sparse timing-constraint graph for CoAlign."""

from __future__ import annotations

import hashlib
import heapq
import math
from collections import defaultdict, deque
from dataclasses import dataclass
from statistics import median
from typing import Literal, cast

import numpy as np

from coalign.contracts import (
    AlignmentComponent,
    AlignmentEdge,
    CoAlignConfig,
    EvidencePoint,
    PairEvidence,
    TimeTransform,
    rational_round_us,
)


def _component_id(asset_ids: list[str] | tuple[str, ...]) -> str:
    payload = "|".join(sorted(asset_ids)).encode("utf-8")
    return hashlib.sha256(b"coalign-component:" + payload).hexdigest()


def _canonical_pair(edge: PairEvidence) -> PairEvidence:
    if edge.asset_a_id <= edge.asset_b_id:
        return edge
    evidence = tuple(
        point.model_copy(
            update={
                "left_time_us": point.right_time_us,
                "right_time_us": point.left_time_us,
            }
        )
        for point in edge.evidence
    )
    return edge.model_copy(
        update={
            "asset_a_id": edge.asset_b_id,
            "asset_b_id": edge.asset_a_id,
            "offset_us": None if edge.offset_us is None else -edge.offset_us,
            "evidence": evidence,
        }
    )


def _edge_key(edge: PairEvidence) -> tuple[str, str]:
    return (edge.asset_a_id, edge.asset_b_id)


def _components(asset_ids: set[str], edges: list[PairEvidence]) -> list[list[str]]:
    adjacency: dict[str, set[str]] = defaultdict(set)
    for edge in sorted(edges, key=_edge_key):
        adjacency[edge.asset_a_id].add(edge.asset_b_id)
        adjacency[edge.asset_b_id].add(edge.asset_a_id)
    seen: set[str] = set()
    result: list[list[str]] = []
    for root in sorted(asset_ids):
        if root in seen:
            continue
        queue = deque([root])
        seen.add(root)
        rows: list[str] = []
        while queue:
            node = queue.popleft()
            rows.append(node)
            for neighbor in sorted(adjacency[node]):
                if neighbor not in seen:
                    seen.add(neighbor)
                    queue.append(neighbor)
        if len(rows) > 1:
            result.append(sorted(rows))
    return result


def _reference(asset_ids: list[str], edges: list[PairEvidence]) -> str:
    support: dict[str, float] = defaultdict(float)
    span: dict[str, int] = defaultdict(int)
    for edge in sorted(edges, key=_edge_key):
        weight = edge.score_raw * math.sqrt(max(edge.support_count, 1))
        for asset_id in (edge.asset_a_id, edge.asset_b_id):
            support[asset_id] += weight
            span[asset_id] = max(span[asset_id], edge.time_span_us)
    return min(asset_ids, key=lambda item: (-support[item], -span[item], item))


def _initial_translation(
    component: list[str], edges: list[PairEvidence], reference: str
) -> dict[str, float]:
    adjacency: dict[str, list[tuple[str, float]]] = defaultdict(list)
    for edge in sorted(edges, key=_edge_key):
        if edge.offset_us is None:
            continue
        adjacency[edge.asset_a_id].append((edge.asset_b_id, float(edge.offset_us)))
        adjacency[edge.asset_b_id].append((edge.asset_a_id, float(-edge.offset_us)))
    values = {asset_id: 0.0 for asset_id in component}
    seen = {reference}
    queue = deque([reference])
    while queue:
        source = queue.popleft()
        for target, delta in sorted(adjacency[source]):
            if target in seen:
                continue
            values[target] = values[source] + delta
            seen.add(target)
            queue.append(target)
    return values


def _evidence_support(edge: PairEvidence) -> tuple[int, int, int]:
    rows = [point for point in edge.evidence if point.weight > 0]
    left = len({point.left_time_us for point in rows})
    right = len({point.right_time_us for point in rows})
    return len(rows), min(left, right), len(
        {(point.left_time_us // 5_000_000, point.right_time_us // 5_000_000) for point in rows}
    )


def _edge_reliability(edge: PairEvidence, config: CoAlignConfig) -> float:
    """Evidence-quality score used only to compare conflicting explanations.

    A high self-reported pair score cannot dominate when it comes from one weak
    anchor. The result is a raw ranking, not a calibrated probability.
    """

    valid = [
        point
        for point in edge.evidence
        if point.weight >= config.minimum_exact_evidence_weight
    ]
    if not valid:
        return 0.0
    independent = min(
        len({point.left_time_us for point in valid}),
        len({point.right_time_us for point in valid}),
    )
    support = min(1.0, independent / 8.0)
    point_weight = median(point.weight * point.score_raw for point in valid)
    modalities = max(1, len(set(edge.corroborating_modalities)))
    modality_factor = min(1.30, 0.80 + 0.20 * modalities)
    status_factor = 1.12 if edge.status == "EXACT_SYNC" else 1.0
    uncertainty = max(edge.uncertainty_us or 0, config.translation_uncertainty_floor_us)
    uncertainty_factor = 1.0 / (
        1.0 + uncertainty / max(1.0, float(config.cycle_reject_threshold_us))
    )
    return (
        max(edge.score_raw, 0.0)
        * point_weight
        * (0.30 + 0.70 * support)
        * modality_factor
        * status_factor
        * uncertainty_factor
    )


def _exact_edge(edge: PairEvidence, config: CoAlignConfig) -> bool:
    if edge.status != "EXACT_SYNC" or edge.offset_us is None:
        return False
    if any(
        reason
        in {
            "COMPARISON_BUDGET_EXHAUSTED",
            "AUDIO_VISUAL_OFFSET_CONFLICT",
            "VISUAL_TIME_SUPPORT_INSUFFICIENT_OR_CONFLICTING",
        }
        for reason in edge.reasons
    ):
        return False
    valid = [
        point
        for point in edge.evidence
        if point.weight >= config.minimum_exact_evidence_weight
    ]
    independent = min(
        len({point.left_time_us for point in valid}),
        len({point.right_time_us for point in valid}),
    )
    return (
        independent >= config.minimum_exact_independent_points
        and len(set(edge.corroborating_modalities)) >= config.minimum_exact_modalities
    )


def solve_translation(
    component: list[str],
    edges: list[PairEvidence],
    ref: str,
    config: CoAlignConfig,
) -> tuple[dict[str, float], dict[tuple[str, str], float], int]:
    variables = [asset_id for asset_id in sorted(component) if asset_id != ref]
    index = {asset_id: position for position, asset_id in enumerate(variables)}
    timed = sorted(
        [edge for edge in edges if edge.offset_us is not None],
        key=_edge_key,
    )
    if not timed:
        return {asset_id: 0.0 for asset_id in component}, {}, 0
    base_weights = np.asarray(
        [max(_edge_reliability(edge, config), 1e-9) for edge in timed],
        dtype=np.float64,
    )
    matrix = np.zeros((len(timed), len(variables)), dtype=np.float64)
    target = np.zeros(len(timed), dtype=np.float64)
    for row, edge in enumerate(timed):
        assert edge.offset_us is not None
        if edge.asset_a_id in index:
            matrix[row, index[edge.asset_a_id]] -= 1.0
        if edge.asset_b_id in index:
            matrix[row, index[edge.asset_b_id]] += 1.0
        target[row] = edge.offset_us
    current = _initial_translation(component, timed, ref)
    last_iteration = 0
    for iteration in range(1, config.irls_iterations + 1):
        last_iteration = iteration
        solution_vector = np.asarray([current[item] for item in variables], dtype=np.float64)
        residual = matrix @ solution_vector - target
        absolute = np.abs(residual)
        robust = np.where(
            absolute <= config.robust_huber_delta_us,
            1.0,
            config.robust_huber_delta_us / np.maximum(absolute, 1.0),
        )
        weighted = matrix * np.sqrt(base_weights * robust)[:, None]
        weighted_target = target * np.sqrt(base_weights * robust)
        updated, *_ = np.linalg.lstsq(weighted, weighted_target, rcond=None)
        candidates = {ref: 0.0, **dict(zip(variables, updated.tolist(), strict=True))}
        delta = max((abs(candidates[item] - current[item]) for item in component), default=0.0)
        current = candidates
        if delta <= config.irls_tolerance_us:
            break
    residuals = {
        _edge_key(edge): (
            current[edge.asset_b_id]
            - current[edge.asset_a_id]
            - float(cast(int, edge.offset_us))
        )
        for edge in timed
    }
    return current, residuals, last_iteration


def _time_support(edges: list[PairEvidence], asset_id: str) -> tuple[int, int, int]:
    times: list[int] = []
    for edge in edges:
        for point in edge.evidence:
            if edge.asset_a_id == asset_id:
                times.append(point.left_time_us)
            elif edge.asset_b_id == asset_id:
                times.append(point.right_time_us)
    if not times:
        return 0, 0, 0
    times.sort()
    return len(set(times)), times[-1] - times[0], len(
        {value // 5_000_000 for value in times}
    )


@dataclass(frozen=True)
class _AffineFit:
    rates: dict[str, float]
    biases: dict[str, float]
    rate_uncertainty: dict[str, float]
    uncertainty_us: dict[str, int]
    residuals: dict[tuple[str, str], float]
    condition: float
    valid_start_us: int
    valid_end_us: int

    @property
    def median_abs_residual_us(self) -> int:
        return round(median(abs(value) for value in self.residuals.values()))


def _fit_affine(
    component: list[str],
    edges: list[PairEvidence],
    reference: str,
    config: CoAlignConfig,
) -> tuple[_AffineFit | None, str | None]:
    support = {asset_id: _time_support(edges, asset_id) for asset_id in component}
    if any(
        count < config.drift_min_points_per_asset
        or span < config.drift_min_time_span_us
        or clusters < config.drift_min_time_clusters
        for count, span, clusters in support.values()
    ):
        return None, "DRIFT_TIME_SPAN_OR_CLUSTER_SUPPORT_INSUFFICIENT"
    variables = [asset_id for asset_id in sorted(component) if asset_id != reference]
    index = {asset_id: position for position, asset_id in enumerate(variables)}
    all_times = [
        value
        for edge in edges
        for point in edge.evidence
        for value in (point.left_time_us, point.right_time_us)
    ]
    if not all_times:
        return None, "DRIFT_EVIDENCE_EMPTY"
    center = float(median(all_times))
    scale = float(max(max(all_times) - min(all_times), 1))
    rows: list[np.ndarray] = []
    targets: list[float] = []
    weights: list[float] = []
    point_rows: list[tuple[PairEvidence, EvidencePoint]] = []
    for edge in sorted(edges, key=_edge_key):
        for point in edge.evidence:
            row = np.zeros(len(variables) * 2, dtype=np.float64)
            if edge.asset_a_id in index:
                position = index[edge.asset_a_id]
                row[position * 2] = (point.left_time_us - center) / scale
                row[position * 2 + 1] = 1.0
            if edge.asset_b_id in index:
                position = index[edge.asset_b_id]
                row[position * 2] -= (point.right_time_us - center) / scale
                row[position * 2 + 1] -= 1.0
            rows.append(row)
            targets.append((point.right_time_us - point.left_time_us) / scale)
            weights.append(max(1e-9, point.weight * edge.score_raw))
            point_rows.append((edge, point))
    matrix = np.asarray(rows, dtype=np.float64)
    target_array = np.asarray(targets, dtype=np.float64)
    base_weights = np.asarray(weights, dtype=np.float64)
    weighted = matrix * np.sqrt(base_weights)[:, None]
    rank = int(np.linalg.matrix_rank(weighted))
    if rank < len(variables) * 2:
        return None, "DRIFT_DESIGN_MATRIX_RANK_DEFICIENT"
    singular = np.linalg.svd(weighted, compute_uv=False)
    condition = float(singular[0] / max(singular[-1], 1e-12))
    if not np.isfinite(condition) or condition > config.drift_condition_max:
        return None, "DRIFT_DESIGN_MATRIX_ILL_CONDITIONED"

    values, *_ = np.linalg.lstsq(weighted, target_array * np.sqrt(base_weights), rcond=None)
    robust = np.ones_like(base_weights)
    huber_normalized = config.robust_huber_delta_us / scale
    for _iteration in range(config.irls_iterations):
        residual = matrix @ values - target_array
        robust = np.where(
            np.abs(residual) <= huber_normalized,
            1.0,
            huber_normalized / np.maximum(np.abs(residual), 1e-15),
        )
        iteration_weight = np.sqrt(base_weights * robust)
        values, *_ = np.linalg.lstsq(
            matrix * iteration_weight[:, None],
            target_array * iteration_weight,
            rcond=None,
        )

    rates = {reference: 1.0}
    biases = {reference: 0.0}
    rate_uncertainty = {reference: 0.0}
    uncertainty_us = {reference: config.translation_uncertainty_floor_us}
    for asset_id, position in index.items():
        rate_delta = float(values[position * 2])
        normalized_intercept = float(values[position * 2 + 1])
        rate = 1.0 + rate_delta
        bias = normalized_intercept * scale - rate_delta * center
        rates[asset_id] = rate
        biases[asset_id] = bias
        if not all(
            np.isfinite(value)
            for value in (rate_delta, normalized_intercept, rate, bias)
        ):
            return None, "DRIFT_NON_FINITE_PARAMETER"
        if rate <= 0.95 or rate >= 1.05:
            return None, "DRIFT_RATE_OUTSIDE_PHYSICAL_GUARD"
        design = matrix * np.sqrt(base_weights * robust)[:, None]
        covariance = np.linalg.pinv(design.T @ design)
        residual = matrix @ values - target_array
        degrees = max(1, len(target_array) - len(variables) * 2)
        sigma2 = float(
            np.sum(base_weights * robust * residual * residual) / degrees
        )
        covariance *= max(sigma2, 1e-18)
        rate_std = math.sqrt(max(0.0, float(covariance[position * 2, position * 2])))
        intercept_std = math.sqrt(
            max(0.0, float(covariance[position * 2 + 1, position * 2 + 1]))
        )
        center_shift = max(
            abs(min(all_times) - center),
            abs(max(all_times) - center),
        )
        map_std = math.sqrt(
            max(
                0.0,
                (scale * intercept_std) ** 2
                + (center_shift * rate_std) ** 2,
            )
        )
        rate_uncertainty[asset_id] = rate_std
        uncertainty_us[asset_id] = max(
            config.translation_uncertainty_floor_us,
            round(2.0 * map_std),
        )

    residuals: dict[tuple[str, str], float] = {}
    for edge, point in point_rows:
        left = (
            rates[edge.asset_a_id] * point.left_time_us
            + biases[edge.asset_a_id]
        )
        right = (
            rates[edge.asset_b_id] * point.right_time_us
            + biases[edge.asset_b_id]
        )
        mapped_left = rational_round_us(
            point.left_time_us,
            round(rates[edge.asset_a_id] * 1_000_000),
            1_000_000,
        ) + round(biases[edge.asset_a_id])
        mapped_right = rational_round_us(
            point.right_time_us,
            round(rates[edge.asset_b_id] * 1_000_000),
            1_000_000,
        ) + round(biases[edge.asset_b_id])
        residuals.setdefault(_edge_key(edge), 0.0)
        residuals[_edge_key(edge)] = max(
            residuals[_edge_key(edge)],
            abs(float(mapped_left - mapped_right)),
        )
        if not np.isfinite(left) or not np.isfinite(right):
            return None, "DRIFT_NON_FINITE_RESIDUAL"
    return (
        _AffineFit(
            rates=rates,
            biases=biases,
            rate_uncertainty=rate_uncertainty,
            uncertainty_us=uncertainty_us,
            residuals=residuals,
            condition=condition,
            valid_start_us=min(all_times),
            valid_end_us=max(all_times),
        ),
        None,
    )


def solve_affine(
    component: list[str],
    edges: list[PairEvidence],
    reference: str,
    config: CoAlignConfig,
) -> tuple[dict[str, tuple[float, float]] | None, str | None]:
    fit, reason = _fit_affine(component, edges, reference, config)
    if fit is None:
        return None, reason
    return (
        {
            asset_id: (fit.rates[asset_id], fit.biases[asset_id])
            for asset_id in sorted(component)
        },
        None,
    )


def _fundamental_inconsistent_cycles(
    component: list[str],
    edges: list[PairEvidence],
    threshold_us: int,
) -> list[list[PairEvidence]]:
    parent = {asset_id: asset_id for asset_id in component}

    def find(value: str) -> str:
        while parent[value] != value:
            parent[value] = parent[parent[value]]
            value = parent[value]
        return value

    def union(left: str, right: str) -> bool:
        left_root, right_root = find(left), find(right)
        if left_root == right_root:
            return False
        parent[max(left_root, right_root)] = min(left_root, right_root)
        return True

    tree_edges: list[PairEvidence] = []
    non_tree: list[PairEvidence] = []
    for edge in sorted(edges, key=_edge_key):
        if union(edge.asset_a_id, edge.asset_b_id):
            tree_edges.append(edge)
        else:
            non_tree.append(edge)
    if not non_tree:
        return []
    adjacency: dict[str, list[tuple[str, float, PairEvidence]]] = defaultdict(list)
    for edge in tree_edges:
        assert edge.offset_us is not None
        adjacency[edge.asset_a_id].append(
            (edge.asset_b_id, float(edge.offset_us), edge)
        )
        adjacency[edge.asset_b_id].append(
            (edge.asset_a_id, float(-edge.offset_us), edge)
        )

    def path(
        start: str, target: str
    ) -> tuple[float, list[PairEvidence]] | None:
        queue: deque[tuple[str, float, list[PairEvidence]]] = deque(
            [(start, 0.0, [])]
        )
        seen = {start}
        while queue:
            node, delta, rows = queue.popleft()
            if node == target:
                return delta, rows
            for neighbor, step, edge in sorted(adjacency[node], key=lambda item: item[0]):
                if neighbor in seen:
                    continue
                seen.add(neighbor)
                queue.append((neighbor, delta + step, [*rows, edge]))
        return None

    conflicts: list[list[PairEvidence]] = []
    for closing in non_tree:
        assert closing.offset_us is not None
        tree_path = path(closing.asset_b_id, closing.asset_a_id)
        if tree_path is None:
            continue
        path_delta, path_edges = tree_path
        residual = float(closing.offset_us) + path_delta
        if abs(residual) > threshold_us:
            conflicts.append([closing, *path_edges])
    return conflicts


def _identify_lowest_reliability(
    edges: list[PairEvidence],
    config: CoAlignConfig,
) -> PairEvidence | None:
    ranked = sorted(
        ((_edge_reliability(edge, config), _edge_key(edge), edge) for edge in edges),
        key=lambda item: (item[0], item[1]),
    )
    if len(ranked) < 2:
        return None
    lowest, second = ranked[0], ranked[1]
    if lowest[0] <= 0:
        return None
    margin = second[0] - lowest[0]
    ratio = second[0] / lowest[0]
    if margin < config.edge_identification_margin and ratio < config.edge_identification_ratio:
        return None
    return lowest[2]


def _identify_residual_outlier(
    edges: list[PairEvidence],
    outliers: list[PairEvidence],
    config: CoAlignConfig,
) -> PairEvidence | None:
    ranked = sorted(
        ((_edge_reliability(edge, config), _edge_key(edge), edge) for edge in edges),
        key=lambda item: (item[0], item[1]),
    )
    if len(ranked) < 2:
        return None
    lowest = ranked[0]
    if lowest[2] not in outliers:
        return None
    second = ranked[1]
    if lowest[0] <= 0:
        return None
    margin = second[0] - lowest[0]
    ratio = second[0] / lowest[0]
    if margin < config.edge_identification_margin and ratio < config.edge_identification_ratio:
        return None
    return lowest[2]


def _path_edges(
    component: list[str],
    edges: list[PairEvidence],
    reference: str,
    config: CoAlignConfig,
) -> dict[str, tuple[PairEvidence, ...]]:
    adjacency: dict[str, list[tuple[str, PairEvidence]]] = defaultdict(list)
    for edge in edges:
        adjacency[edge.asset_a_id].append((edge.asset_b_id, edge))
        adjacency[edge.asset_b_id].append((edge.asset_a_id, edge))
    result: dict[str, tuple[PairEvidence, ...]] = {reference: ()}
    costs: dict[str, tuple[int, int, int]] = {reference: (0, 0, 0)}
    serial = 0
    queue: list[tuple[tuple[int, int, int], int, str]] = [((0, 0, 0), serial, reference)]
    while queue:
        cost, _order, node = heapq.heappop(queue)
        if cost != costs[node]:
            continue
        for neighbor, edge in sorted(adjacency[node], key=lambda item: item[0]):
            edge_cost = (
                0 if _exact_edge(edge, config) else 1,
                edge.uncertainty_us or config.translation_uncertainty_floor_us,
                0,
            )
            candidate = (
                cost[0] + edge_cost[0],
                cost[1] + edge_cost[1],
                cost[2] + 1,
            )
            if neighbor in costs and candidate >= costs[neighbor]:
                continue
            result[neighbor] = (*result[node], edge)
            costs[neighbor] = candidate
            serial += 1
            heapq.heappush(queue, (candidate, serial, neighbor))
    return result


def _asset_time_support(
    asset_id: str,
    path: tuple[PairEvidence, ...],
) -> list[int]:
    times: list[int] = []
    for edge in path:
        for point in edge.evidence:
            if edge.asset_a_id == asset_id:
                times.append(point.left_time_us)
            elif edge.asset_b_id == asset_id:
                times.append(point.right_time_us)
    return times


def _safe_rate_fraction(rate: float) -> tuple[int, int]:
    denominator = 1_000_000
    numerator = max(1, round(rate * denominator))
    return numerator, denominator


def build_alignment_graph(
    asset_ids: set[str],
    pairs: list[PairEvidence],
    config: CoAlignConfig,
) -> tuple[
    list[PairEvidence],
    list[AlignmentEdge],
    list[AlignmentComponent],
    int,
]:
    canonical_pairs = [_canonical_pair(pair) for pair in pairs]
    timing = [
        pair
        for pair in canonical_pairs
        if pair.offset_us is not None
        and pair.status in {"EXACT_SYNC", "OFFSET_ONLY", "DRIFT_INSUFFICIENT"}
    ]
    rejected: set[tuple[str, str]] = set()
    suspended: set[tuple[str, str]] = set()
    total_iterations = 0

    for _rebuild in range(config.max_edge_rebuilds):
        active = [
            edge
            for edge in timing
            if _edge_key(edge) not in rejected and _edge_key(edge) not in suspended
        ]
        rebuilt = False
        for group in _components(asset_ids, active):
            group_set = set(group)
            group_edges = [
                edge
                for edge in active
                if edge.asset_a_id in group_set and edge.asset_b_id in group_set
            ]
            conflicts = _fundamental_inconsistent_cycles(
                group,
                group_edges,
                config.cycle_reject_threshold_us,
            )
            if conflicts:
                involved = {
                    _edge_key(edge)
                    for cycle in conflicts
                    for edge in cycle
                }
                involved_edges = [
                    edge for edge in group_edges if _edge_key(edge) in involved
                ]
                suspect = _identify_lowest_reliability(involved_edges, config)
                if suspect is None:
                    suspended.update(_edge_key(edge) for edge in group_edges)
                    rebuilt = True
                    break
                rejected.add(_edge_key(suspect))
                rebuilt = True
                break
        if rebuilt:
            continue
        for group in _components(asset_ids, active):
            group_set = set(group)
            group_edges = [
                edge
                for edge in active
                if edge.asset_a_id in group_set and edge.asset_b_id in group_set
            ]
            reference = _reference(group, group_edges)
            _, residuals, iterations = solve_translation(
                group, group_edges, reference, config
            )
            total_iterations += iterations
            outliers = [
                edge
                for edge in group_edges
                if abs(residuals.get(_edge_key(edge), 0.0))
                > config.edge_reject_threshold_us
            ]
            if outliers:
                suspect = _identify_residual_outlier(
                    group_edges, outliers, config
                )
                if suspect is None:
                    suspended.update(_edge_key(edge) for edge in group_edges)
                else:
                    rejected.add(_edge_key(suspect))
                rebuilt = True
                break
        if not rebuilt:
            break

    # Always validate the final accepted edge set. If the bounded rebuild budget
    # was exhausted, unresolved components are made explicitly ambiguous.
    active = [
        edge
        for edge in timing
        if _edge_key(edge) not in rejected and _edge_key(edge) not in suspended
    ]
    for group in _components(asset_ids, active):
        group_set = set(group)
        group_edges = [
            edge
            for edge in active
            if edge.asset_a_id in group_set and edge.asset_b_id in group_set
        ]
        if _fundamental_inconsistent_cycles(
            group, group_edges, config.cycle_reject_threshold_us
        ):
            suspended.update(_edge_key(edge) for edge in group_edges)
    active = [
        edge
        for edge in timing
        if _edge_key(edge) not in rejected and _edge_key(edge) not in suspended
    ]

    final_residuals: dict[tuple[str, str], float] = {}
    components: list[AlignmentComponent] = []
    for group in _components(asset_ids, active):
        group_set = set(group)
        group_edges = [
            edge
            for edge in active
            if edge.asset_a_id in group_set and edge.asset_b_id in group_set
        ]
        reference = _reference(group, group_edges)
        translation, residuals, iterations = solve_translation(
            group, group_edges, reference, config
        )
        total_iterations += iterations
        final_residuals.update(residuals)
        residual_values = [abs(value) for value in residuals.values()]
        translation_error = round(median(residual_values)) if residual_values else 0
        affine, drift_reason = _fit_affine(group, group_edges, reference, config)
        affine_supported = False
        if affine is not None:
            rate_supported = any(
                abs(affine.rates[asset_id] - 1.0)
                >= max(config.affine_min_rate_delta, 2.0 * affine.rate_uncertainty[asset_id])
                for asset_id in group
                if asset_id != reference
            )
            improvement = translation_error - affine.median_abs_residual_us
            affine_supported = rate_supported and improvement >= (
                config.affine_min_residual_improvement_us
            )
        model: Literal["AFFINE", "TRANSLATION"] = (
            "AFFINE" if affine_supported and affine is not None else "TRANSLATION"
        )
        paths = _path_edges(group, group_edges, reference, config)
        exact_edges = {
            _edge_key(edge) for edge in group_edges if _exact_edge(edge, config)
        }
        exact_adjacency: dict[str, set[str]] = defaultdict(set)
        for edge in group_edges:
            if _edge_key(edge) in exact_edges:
                exact_adjacency[edge.asset_a_id].add(edge.asset_b_id)
                exact_adjacency[edge.asset_b_id].add(edge.asset_a_id)
        exact_reachable = {reference}
        queue = deque([reference])
        while queue:
            node = queue.popleft()
            for neighbor in sorted(exact_adjacency[node]):
                if neighbor not in exact_reachable:
                    exact_reachable.add(neighbor)
                    queue.append(neighbor)

        transforms: list[TimeTransform] = []
        component_reasons: set[str] = set()
        for asset_id in sorted(group):
            path = paths[asset_id]
            support_times = _asset_time_support(asset_id, path)
            if asset_id == reference:
                support_times = [
                    point.left_time_us
                    for edge in group_edges
                    for point in edge.evidence
                    if edge.asset_a_id == asset_id
                ] + [
                    point.right_time_us
                    for edge in group_edges
                    for point in edge.evidence
                    if edge.asset_b_id == asset_id
                ]
            if not support_times:
                component_reasons.add("ALIGNMENT_EVIDENCE_RANGE_EMPTY")
                support_times = [0]
            status: Literal["EXACT_SYNC", "OFFSET_ONLY"] = (
                "EXACT_SYNC" if asset_id in exact_reachable else "OFFSET_ONLY"
            )
            if status == "OFFSET_ONLY":
                component_reasons.add("COMPONENT_CONTAINS_OFFSET_ONLY_ASSETS")
            if model == "AFFINE" and affine is not None:
                rate, bias = affine.rates[asset_id], affine.biases[asset_id]
                model_uncertainty = affine.uncertainty_us[asset_id]
            else:
                rate, bias = 1.0, translation[asset_id]
                model_uncertainty = (
                    config.translation_uncertainty_floor_us
                    if asset_id == reference
                    else max(
                        config.translation_uncertainty_floor_us,
                        round(
                            median(
                                edge.uncertainty_us
                                or config.translation_uncertainty_floor_us
                                for edge in path
                            )
                        )
                        if path
                        else config.translation_uncertainty_floor_us,
                    )
                )
            path_uncertainty = sum(
                edge.uncertainty_us or config.translation_uncertainty_floor_us
                for edge in path
            )
            uncertainty = max(
                config.translation_uncertainty_floor_us,
                model_uncertainty + path_uncertainty,
                round(median(residual_values)) if residual_values else 0,
            )
            reasons: list[str] = []
            if status == "OFFSET_ONLY":
                reasons.append("EXACT_PATH_TO_REFERENCE_NOT_PROVEN")
            if model == "TRANSLATION" and drift_reason:
                reasons.append(drift_reason)
            if affine_supported and rate != 1.0:
                reasons.append("DRIFT_MODEL_SUPPORTED_WITH_UNCERTAINTY")
            rate_num, rate_den = _safe_rate_fraction(rate)
            transforms.append(
                TimeTransform(
                    asset_id=asset_id,
                    component_id=_component_id(group),
                    reference_asset_id=reference,
                    model_type=model,
                    a_num=rate_num,
                    a_den=rate_den,
                    b_us=round(bias),
                    valid_source_start_us=min(support_times),
                    valid_source_end_us=max(support_times),
                    evidence_start_us=min(support_times),
                    evidence_end_us=max(support_times),
                    uncertainty_us=uncertainty,
                    status=status,
                    reasons=tuple(reasons),
                )
            )
        complex_cycles = [
            row
            for row in _fundamental_inconsistent_cycles(
                group, group_edges, config.cycle_reject_threshold_us
            )
        ]
        if complex_cycles:
            component_reasons.add("FINAL_COMPONENT_CONFLICT_NOT_CONVERGED")
        components.append(
            AlignmentComponent(
                component_id=_component_id(group),
                reference_asset_id=reference,
                asset_ids=tuple(sorted(group)),
                model_type=model,
                max_cycle_residual_us=0,
                median_abs_residual_us=translation_error,
                transforms=tuple(transforms),
                reasons=tuple(sorted(component_reasons)),
            )
        )

    edges: list[AlignmentEdge] = []
    for pair in canonical_pairs:
        key = _edge_key(pair)
        weight = min(1.0, max(_edge_reliability(pair, config), 0.01))
        if pair.offset_us is None:
            edges.append(
                AlignmentEdge(
                    asset_a_id=pair.asset_a_id,
                    asset_b_id=pair.asset_b_id,
                    status="EVENT_ONLY" if pair.status == "EVENT_ONLY" else "REJECTED",
                    delta_us=None,
                    weight=weight,
                    uncertainty_us=0,
                    residual_us=None,
                    reasons=pair.reasons,
                )
            )
        elif key in rejected:
            edges.append(
                AlignmentEdge(
                    asset_a_id=pair.asset_a_id,
                    asset_b_id=pair.asset_b_id,
                    status="REJECTED",
                    delta_us=pair.offset_us,
                    weight=weight,
                    uncertainty_us=pair.uncertainty_us or 0,
                    residual_us=(
                        round(final_residuals[key]) if key in final_residuals else None
                    ),
                    reasons=("GLOBAL_CONSTRAINT_INCONSISTENT_LOW_RELIABILITY_EDGE",),
                )
            )
        elif key in suspended:
            edges.append(
                AlignmentEdge(
                    asset_a_id=pair.asset_a_id,
                    asset_b_id=pair.asset_b_id,
                    status="SUSPENDED",
                    delta_us=pair.offset_us,
                    weight=weight,
                    uncertainty_us=pair.uncertainty_us or 0,
                    residual_us=None,
                    reasons=(
                        "CYCLE_CONFLICT_NOT_IDENTIFIABLE"
                        if _edge_key(pair) in suspended
                        else "ALIGNMENT_COMPONENT_AMBIGUOUS",
                    ),
                )
            )
        else:
            edges.append(
                AlignmentEdge(
                    asset_a_id=pair.asset_a_id,
                    asset_b_id=pair.asset_b_id,
                    status="ACCEPTED",
                    delta_us=pair.offset_us,
                    weight=weight,
                    uncertainty_us=(
                        pair.uncertainty_us or config.translation_uncertainty_floor_us
                    ),
                    residual_us=(
                        round(final_residuals[key]) if key in final_residuals else 0
                    ),
                    reasons=pair.reasons,
                )
            )
    return canonical_pairs, edges, components, total_iterations


__all__ = [
    "build_alignment_graph",
    "rational_round_us",
    "solve_affine",
    "solve_translation",
]
